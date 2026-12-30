#include "sdk/host/cli.hpp"
#include "engines/hypergraph/rewrite.hpp"
#include "sdk/host/expression.hpp"
#include "sdk/host/rule.hpp"
#include "sdk/host/regional.hpp"
#include <chrono>
#include <cstddef>
#include <cstdlib>
#include <dlfcn.h>
#include <memory>
#include <unistd.h>

namespace biosphere::sdk {
namespace {
const BioHost host = {
    sizeof(BioHost),
    BIO_MAJOR,
    BIO_MINOR,
    [](uint64_t n) -> void * { return n <= 65536 ? std::calloc(1, n) : nullptr; },
    std::free,
    [](const char *msg, uint32_t size) { std::cerr.write(msg, std::min(size, 4096u)) << '\n'; }};

struct Plugin {
    Json manifest;
    std::unique_ptr<void, int (*)(void *)> handle{nullptr, dlclose};
    const BioPlugin *p = nullptr;
    bool checkpoint = false;

    explicit Plugin(const fs::path &dir, uint32_t expected = 0) {
        manifest = parse_json(read(dir / "manifest.json", 8192));
        auto &m = manifest;
        check(m.at("manifest_version") == 1 && m.at("abi_major") == BIO_MAJOR &&
                  bounded(m.at("abi_minor"), BIO_MINOR, "ABI minor") <= BIO_MINOR,
              "incompatible plugin ABI");
        const unsigned kind = m.at("kind") == "engine" ? BIO_ENGINE : BIO_OBSERVER;
        check((!expected || expected == kind) &&
                  (kind == BIO_ENGINE || m.at("kind") == "observer") &&
                  m.at("state_schema") == "torus-u8.v1" && m.at("target") == "cpu" &&
                  m.at("id").is_string() && !m.at("id").get<std::string>().empty() &&
                  m.at("version").is_string() && m.at("operation").is_string() &&
                  (kind != BIO_ENGINE || m.at("operation") == "outer-totalistic.v1"),
              "incompatible plugin manifest");
        checkpoint = m.at("checkpoint").get<bool>();
        handle.reset(dlopen(fs::absolute(dir / "plugin.so").c_str(), RTLD_LOCAL | RTLD_NOW));
        if (!handle)
            throw std::runtime_error(dlerror());
        auto query = reinterpret_cast<BioQuery>(dlsym(handle.get(), "bio_plugin_query"));
        check(query && query(&host, &p) == BIO_OK && p && p->size >= offsetof(BioPlugin, save) &&
                  p->major == BIO_MAJOR && p->minor == m.at("abi_minor") && p->kind == kind &&
                  p->id && p->id_length <= 128 && m.at("id") == std::string(p->id, p->id_length),
              "invalid plugin descriptor");
        if (kind == BIO_ENGINE)
            check(p->validate && p->create && p->advance_until && p->acquire_view &&
                      p->release_view && p->destroy,
                  "missing engine operation");
        else
            check(p->observe, "missing observer operation");
        if (checkpoint)
            check(kind == BIO_ENGINE && p->minor >= 1 && p->size >= offsetof(BioPlugin, begin_read) &&
                      p->save && p->restore,
                  "checkpoint extension unsupported");
        if (kind == BIO_ENGINE && p->minor >= 2)
            check(p->size >= sizeof(BioPlugin) && p->begin_read && p->read_view && p->end_read,
                  "missing checked read operations");
        manifest["binary_sha256"] = file_digest(dir / "plugin.so");
    }
};

struct World {
    const BioPlugin *p;
    void *ptr = nullptr;
    World(const Plugin &engine, const BioRule &rule) : p(engine.p) {
        check(p->validate(&rule) == BIO_OK, "invalid plugin parameters");
        check(p->create(&host, &rule, &ptr) == BIO_OK && ptr, "plugin create failed");
    }
    World(const World &) = delete;
    ~World() { p->destroy(&host, ptr); }
    Json sample(unsigned tick, const BioPlugin *observer) {
        BioView view{};
        view.size = sizeof(view);
        struct Release {
            World &world;
            BioLease token = 0;
            bool held = false;
            int32_t close() {
                held = false;
                return world.p->minor >= 2 ? world.p->end_read(world.ptr, token)
                                           : world.p->release_view(world.ptr);
            }
            ~Release() {
                if (held)
                    close();
            }
        } release{*this};
        if (p->minor >= 2) {
            check(p->begin_read(ptr, &release.token) == BIO_OK, "begin read failed");
            release.held = true;
            check(release.token && p->read_view(ptr, release.token, &view) == BIO_OK,
                  "checked view failed");
        } else {
            check(p->acquire_view(ptr, &view) == BIO_OK, "view failed");
            release.held = true;
        }
        check(view.size >= sizeof(view) && view.tick == tick && view.width == 16 &&
                  view.height == 16 && view.stride == 16 && view.cells,
              "invalid leased view");
        auto row = frame(tick, view.cells);
        if (observer) {
            // Give even a misbehaving observer no writable alias to simulation storage.
            uint8_t copy[256];
            std::copy_n(view.cells, 256, copy);
            const auto *original = view.cells;
            view.cells = copy;
            uint64_t value = 0;
            check(observer->observe(&view, &value) == BIO_OK &&
                      std::equal(copy, copy + 256, original),
                  "observer failed or modified its view");
            row["value"] = value;
        }
        check(release.close() == BIO_OK, "view release failed");
        return row;
    }
    void advance(unsigned tick) {
        check(p->advance_until(ptr, tick, 1) == BIO_OK, "advance failed");
    }
};

Json execute(const Plugin &engine, const Plugin *observer, const BioRule &rule) {
    World world(engine, rule);
    Json frames = Json::array();
    BioSnapshot snapshot{};
    snapshot.size = sizeof(snapshot);
    for (unsigned t = 0; t <= rule.stop; ++t) {
        if (t)
            world.advance(t);
        frames.push_back(world.sample(t, observer ? observer->p : nullptr));
        if (engine.checkpoint && t == rule.stop / 2)
            check(engine.p->save(world.ptr, &snapshot) == BIO_OK && snapshot.tick == t,
                  "save failed");
    }
    if (engine.checkpoint) {
        World child(engine, rule);
        check(engine.p->restore(child.ptr, &snapshot) == BIO_OK, "restore failed");
        for (unsigned t = snapshot.tick; t <= rule.stop; ++t) {
            if (t != snapshot.tick)
                child.advance(t);
            check(child.sample(t, observer ? observer->p : nullptr) == frames[t],
                  "restored trajectory differs");
        }
    }
    return frames;
}

// One project segment per process. Only the public snapshot fields cross
// the process boundary. No native pointers or struct padding are persisted.
Json segment(const Plugin &engine, const Plugin *observer, const Json &request) {
    check(engine.checkpoint && engine.manifest == request.at("engine") &&
              (!observer || observer->manifest == request.at("observer")),
          "native provider mismatch or missing checkpoint extension");
    auto rule = lower(request.at("config"));
    check(engine.p->validate(&rule) == BIO_OK, "invalid plugin parameters");
    if (!request.contains("first"))
        return {{"valid", true}};
    auto first = bounded(request.at("first"), rule.stop, "first");
    auto last = bounded(request.at("last"), rule.stop, "last");
    check(first <= last, "invalid segment");
    World world(engine, rule);
    BioSnapshot snapshot{};
    snapshot.size = sizeof(snapshot);
    if (request.contains("state")) {
        const auto &state = request.at("state");
        auto bits = state.at("bits").get<std::string>();
        check(state.at("tick") == first && bits.size() == 256 &&
                  bits.find_first_not_of("01") == std::string::npos,
              "invalid snapshot");
        snapshot.tick = first;
        for (unsigned i = 0; i < 256; ++i)
            snapshot.cells[i] = static_cast<uint8_t>(bits[i] - '0');
        check(engine.p->restore(world.ptr, &snapshot) == BIO_OK, "restore failed");
    } else {
        check(first == 0, "missing initial snapshot");
    }
    auto views = Json::array(), samples = Json::array();
    for (unsigned tick = first; tick <= last; ++tick) {
        if (tick != first)
            world.advance(tick);
        auto row = world.sample(tick, observer ? observer->p : nullptr);
        if (observer)
            samples.push_back(row.at("value"));
        row.erase("value");
        if (tick == first)
            check(row == (request.contains("state") ? request.at("state") : frame(0, rule.initial)),
                  "incorrect initial or restored view");
        views.push_back(row);
    }
    // Each native observer receives its own copy of the same final view.
    auto measurements = Json::object();
    if (!observer) {
        const auto &providers = request.at("observers");
        check(providers.is_object() && providers.size() <= 8, "invalid observers");
        for (const auto &[key, binding] : providers.items()) {
            Plugin provider(binding.at("path").get<std::string>(), BIO_OBSERVER);
            check(provider.manifest == binding.at("manifest"), "observer changed");
            auto row = world.sample(last, provider.p);
            check(row.at("bits") == views.back().at("bits"), "inconsistent observer view");
            measurements[key] = row.at("value");
        }
    }
    snapshot = {};
    snapshot.size = sizeof(snapshot);
    check(engine.p->save(world.ptr, &snapshot) == BIO_OK && snapshot.size >= sizeof(snapshot) &&
              snapshot.tick == last && frame(last, snapshot.cells) == views.back(),
          "snapshot differs from leased view");
    Json reply = {{"state", views.back()}, {"views", views}, {"samples", samples}};
    if (!observer)
        reply["measurements"] = measurements;
    return reply;
}

Json exercise(const Plugin &plugin, bool benchmark) {
    BioRule rule{sizeof(BioRule), 8, 12, 2, {}};
    rule.initial[15] = rule.initial[0] = rule.initial[1] = 1;
    unsigned repeats = benchmark ? 256 : 1;
    auto start = std::chrono::steady_clock::now();
    for (unsigned i = 0; i < repeats; ++i) {
        if (plugin.p->kind == BIO_ENGINE) {
            World world(plugin, rule);
            check(plugin.p->advance_until(world.ptr, 1, 0) == BIO_BUDGET, "budget contract");
            BioView view{};
            view.size = sizeof(view);
            check(plugin.p->acquire_view(world.ptr, &view) == BIO_OK, "acquire contract");
            check(plugin.p->advance_until(world.ptr, 1, 1) == BIO_BUSY, "view lease contract");
            check(plugin.p->release_view(world.ptr) == BIO_OK, "release contract");
            if (plugin.p->minor >= 2) {
                BioLease old = 0, current = 0;
                auto p = plugin.p;
                check(p->begin_read(world.ptr, &old) == BIO_OK && old &&
                          p->end_read(world.ptr, old) == BIO_OK &&
                          p->begin_read(world.ptr, &current) == BIO_OK && current && current != old,
                      "lease generation contract");
                view.cells = nullptr;
                check(p->read_view(world.ptr, old, &view) == BIO_STALE && !view.cells &&
                          p->end_read(world.ptr, old) == BIO_STALE &&
                          p->release_view(world.ptr) != BIO_OK &&
                          p->advance_until(world.ptr, 1, 1) == BIO_BUSY &&
                          p->read_view(world.ptr, current, &view) == BIO_OK && view.cells &&
                          p->end_read(world.ptr, current) == BIO_OK,
                      "stale read lease contract");
            }
            auto frames = execute(plugin, nullptr, rule);
            uint8_t vertical[256] = {};
            vertical[240] = vertical[0] = vertical[16] = 1;
            check(frames == Json::array({frame(0, rule.initial), frame(1, vertical),
                                         frame(2, rule.initial)}),
                  "blinker contract");
        } else {
            BioView view{sizeof(BioView), 16, 16, 16, 0, rule.initial};
            uint64_t a = 0, b = 0;
            auto original = frame(0, view.cells);
            check(plugin.p->observe(&view, &a) == BIO_OK &&
                      plugin.p->observe(&view, &b) == BIO_OK && a == b &&
                      frame(0, view.cells) == original,
                  "observer purity contract");
        }
    }
    auto duration = std::chrono::steady_clock::now() - start;
    return {{"plugin", plugin.manifest},
            {"passed", true},
            {"iterations", repeats},
            {"elapsed_ns", std::chrono::duration_cast<std::chrono::nanoseconds>(duration).count()}};
}
} // namespace

int command(int argc, char **argv, const fs::path &bin) {
    const std::string op = argc > 2 ? argv[2] : "";
    Json result;
    if (op == "new" && argc == 5) {
        const std::string kind = argv[3];
        check(kind == "engine" || kind == "observer" || kind == "events",
              "expected engine, observer or events");
        auto templates = bin / "sdk-templates";
        if (!fs::is_directory(templates))
            templates = bin.parent_path() / "share/biosphere/sdk-templates";
        fs::path dest = argv[4];
        check(fs::create_directories(dest), "destination already exists");
        if (kind == "events") {
            for (auto name : {"manifest.json", "engine.py", "project.json", "recipe.json",
                              "silence.json", "invalid.json"})
                fs::copy_file(templates / kind / name, dest / name);
        } else {
            for (auto name : {"CMakeLists.txt", "rule.json"})
                fs::copy_file(templates / name, dest / name);
            for (auto name : {"manifest.json", "plugin.c"})
                fs::copy_file(templates / kind / name, dest / name);
            if (kind == "engine") {
                fs::copy_file(templates / kind / "step.h", dest / "step.h");
                for (auto name : {"local.yaml", "world.yaml"})
                    fs::copy_file(templates / name, dest / name);
            }
        }
        result = {{"kind", kind}, {"created", dest.string()}};
    } else if ((op == "check" || op == "bench") && argc == 4) {
        result = exercise(Plugin(argv[3]), op == "bench");
    } else if (op == "describe" && argc == 4) {
        result = Plugin(argv[3]).manifest;
    } else if (op == "segment" && argc == 6) {
        auto request = parse_json(read(argv[5], 65536));
        Plugin engine(argv[3], BIO_ENGINE), observer(argv[4], BIO_OBSERVER);
        result = segment(engine, &observer, request);
    } else if (op == "compose" && argc == 5) {
        result = segment(Plugin(argv[3], BIO_ENGINE), nullptr, parse_json(read(argv[4], 262144)));
    } else if (op == "run" && argc == 7) {
        check(std::string_view(argv[6]) == "cpu",
              "native plugin operation requires cpu; use sdk rule for portable placement");
        auto spec = parse_json(read(argv[5], 16384));
        auto rule = lower(spec);
        if (spec.at("schema") == "static-table.v1")
            spec = normalized(rule);
        Plugin engine(argv[3], BIO_ENGINE), observer(argv[4], BIO_OBSERVER);
        result = {{"schema", "sdk-run.v1"},
                  {"backend", "cpu"},
                  {"engine", engine.manifest},
                  {"observer", observer.manifest},
                  {"rule_sha256", digest(spec.dump())},
                  {"frames", execute(engine, &observer, rule)}};
    } else if (op == "compile" && argc == 4) {
        auto source = read(argv[3], 16384);
        auto doc = draft_source(source).at("document");
        if (doc.value("schema", "") == "regional-rules.v1")
            result = compile_regional(source);
        else
            result = doc.value("target", "") == "ordered_hypergraph" || doc.contains("rules")
                         ? hypergraph::compile_rewrites(source)
                         : compile_expression(source);
    } else if (op == "execute" && (argc == 6 || argc == 7)) {
        const std::string backend = argv[5];
        check(backend == "cpu" || backend == "metal" || backend == "cuda" || backend == "rocm",
              "invalid rule target");
        auto program = parse_json(read(argv[3], 262144));
        if (program.at("schema") == "regional-program.v1" &&
            program.at("plan").at("profile") == "increment_i32") {
            check(backend == "cpu", "checked increments require cpu");
            check(argc == 6 || *argv[6], "missing previous result");
            result = run_increments(program, argv[4], argc == 7 ? argv[6] : "");
        } else if (program.at("schema") == "rewrite-program.v1") {
            check(backend == "cpu", "ordered.rewrite.v1 requires cpu");
            check(argc == 6 || *argv[6], "missing previous result");
            result = hypergraph::execute_rewrites(program, argv[4], argc == 7 ? argv[6] : "");
            if (result.at("status") != "completed" && result.at("status") != "quiescence") {
                std::cout << result.dump() << '\n';
                return 1;
            }
        } else {
            check(argc == 6, "use project laws for binary history restoration");
            auto exe = bin / (backend == "cpu" ? "biosphere-life" : "biosphere-life-" + backend);
            execl(exe.c_str(), exe.c_str(), "--expression", argv[3], argv[4], argv[5],
                  static_cast<char *>(nullptr));
            throw std::runtime_error("lattice.local.v1 unavailable on required backend " + backend);
        }
    } else if (op == "normalize" && argc == 4) {
        auto rule = lower(parse_json(read(argv[3], 16384)));
        auto canonical = normalized(rule);
        result = {{"normalized", canonical}, {"rule_sha256", digest(canonical.dump())},
                  {"birth_mask", rule.birth}, {"survival_mask", rule.survival}};
    } else if (op == "rule" && argc == 5) {
        const std::string backend = argv[4];
        check(backend == "cpu" || backend == "metal" || backend == "cuda" || backend == "rocm",
              "invalid rule target");
        lower(parse_json(read(argv[3], 16384)));
        auto exe = bin / (backend == "cpu" ? "biosphere-life" : "biosphere-life-" + backend);
        execl(exe.c_str(), exe.c_str(), "--rule", argv[3], argv[4], static_cast<char *>(nullptr));
        throw std::runtime_error("outer-totalistic.v1 unavailable on required backend " + backend);
    } else if (op == "migrate" && argc == 5)
        result = migrate(argv[3], argv[4]);
    else if (op == "inspect" && argc == 4)
        result = inspect(argv[3]);
    else
        throw std::runtime_error("sdk new engine|observer|events DIR | describe|check|bench PLUGIN | run "
                                 "ENGINE OBSERVER RULE cpu | "
                                 "compile SOURCE | execute PROGRAM WORLD BACKEND [PREVIOUS] | normalize RULE | rule RULE BACKEND | migrate CAMPAIGN NEW_DIR | inspect DIR");
    std::cout << result.dump() << '\n';
    return 0;
}
} // namespace biosphere::sdk
