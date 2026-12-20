#include "engines/field/field.hpp"
#include "engines/hypergraph/hypergraph.hpp"
#include "engines/lattice/life.hpp"
#include "io/catalog/catalog.hpp"
#include <algorithm>
#include <chrono>
#include <fcntl.h>
#include <iostream>
#include <random>
#include <sys/file.h>
#include <sys/utsname.h>
#include <unistd.h>

namespace biosphere {
namespace {
using namespace std::chrono;
std::string extension(const Json &lock) {
    return lock.at("profile") == "hypergraph" ? ".hg"
           : lock.at("profile") == "field"    ? ".field"
                                              : ".life";
}
struct Lease {
    // Inherited by the worker so recovery waits for any orphan to exit.
    int fd;
    explicit Lease(const fs::path &root)
        : fd(open((root / ".lease").c_str(), O_CREAT | O_RDWR, 0600)) {
        if (fd < 0)
            throw std::system_error(errno, std::generic_category(), "opening campaign lease");
        if (flock(fd, LOCK_EX | LOCK_NB) != 0) {
            close(fd);
            throw std::runtime_error("campaign busy");
        }
    }
    Lease(const Lease &) = delete;
    ~Lease() { close(fd); }
};
auto now_ms() {
    return duration_cast<milliseconds>(system_clock::now().time_since_epoch()).count();
}
std::string binary_id(const fs::path &binary) {
    if (!fs::is_regular_file(binary) || access(binary.c_str(), X_OK) != 0)
        throw std::runtime_error("expected an executable file");
    return file_digest(binary);
}
void save(const fs::path &file, const Json &record) {
    if (fs::exists(file))
        throw std::runtime_error("refusing to replace " + file.string());
    publish(file, record.dump() + "\n");
}
Json open_lock(const fs::path &root) {
    auto original = read(root / "study.yaml");
    auto lock = parse_json(read(root / "study.lock.json", 64 * 1024 * 1024));
    auto expected = compile(original);
    for (auto field : {"binary_sha256", "campaign_id"})
        expected[field] = lock.at(field);
    expected["recipe_sha256"] = digest(original);
    if (expected.at("profile") != "external" && lock.contains("restore"))
        expected["restore"] = lock.at("restore");
    if (expected != lock)
        throw std::runtime_error("recipe or execution lock mismatch");
    return lock;
}
Json attempt_identity(const Json &lock, const Json &job, int n) {
    auto run = job.at("run_id").get<std::string>();
    auto id = digest(lock.at("campaign_id").get<std::string>() + run + std::to_string(n));
    return {{"protocol", 1}, {"run_id", run},          {"attempt_id", id},
            {"ordinal", n},  {"seed", job.at("seed")}, {"binary_sha256", lock.at("binary_sha256")}};
}
Json attempt(const fs::path &dir, const fs::path &binary, const Json &identity, const Json &model,
             int timeout, const Json &lock) {
    auto start = dir / "execution.json", end = dir / "outcome.json";
    auto input = identity;
    if (lock.at("profile") != "external") {
        auto backend = lock.at("recipe").at("execution").at("backend");
        // Preserve the byte representation of existing CPU attempt inputs.
        if (lock.at("profile") != "life" || backend != "cpu")
            input["backend"] = backend;
        input["model"] = model;
        input["record"] = lock.at("recipe").at("record");
        input["stop"] = lock.at("recipe").at("execution").at("stop").at("at");
        if (lock.contains("restore")) {
            auto &restore = lock.at("restore");
            input["restore"] = {
                {"parent", restore.at("parent")},
                {"tick", restore.at("tick")},
                {"sha256", restore.at("hashes").at(identity.at("run_id").get<std::string>())}};
        }
    } else
        input["parameters"] = model.at("parameters");
    if (input.contains("restore") &&
        digest(read(dir / ("restore" + extension(lock)), 16 * 1024 * 1024 + 28)) !=
            input.at("restore").at("sha256").get<std::string>())
        throw std::runtime_error("restore input digest mismatch");
    if (!fs::exists(start)) {
        if (fs::exists(end) || fs::exists(dir / "output") || fs::exists(dir / "logs"))
            throw std::runtime_error("missing attempt start record");
        if (binary.empty())
            return nullptr;
        auto execution = identity;
        execution["started_ms"] = now_ms();
        execution["wall_seconds"] = timeout;
        struct utsname system{};
        if (uname(&system) == 0)
            execution["host"] =
                std::string(system.sysname) + " " + system.release + " " + system.machine;
        publish(dir / "input.json", input.dump() + "\n");
        save(start, execution);
        auto before = steady_clock::now();
        auto outcome = launch(binary, dir, timeout, lock.at("profile") == "field");
        if (lock.at("profile") == "hypergraph" && outcome.at("state") == "completed") {
            auto trace = evidence(dir, outcome);
            auto reason = trace.at("stop_reason");
            outcome["reason"] = reason;
            if (reason == "edge_capacity" || reason == "id_exhaustion")
                outcome["state"] = "stopped";
            else if (reason != "quiescence" && reason != "horizon")
                throw std::runtime_error("unknown hypergraph stop");
        }
        outcome["elapsed_ms"] = duration_cast<milliseconds>(steady_clock::now() - before).count();
        outcome["ended_ms"] = now_ms();
        outcome.update(identity);
        save(end, outcome);
    }
    auto execution = parse_json(read(start));
    for (auto &[key, value] : identity.items())
        if (execution.at(key) != value)
            throw std::runtime_error("attempt start identity mismatch");
    if (read(dir / "input.json", 8 * 1024 * 1024) != input.dump() + "\n")
        throw std::runtime_error("attempt input mismatch");
    if (!fs::exists(end)) {
        auto lost = identity;
        lost.update({{"state", "failed"},
                     {"reason", "interrupted"},
                     {"code", nullptr},
                     {"elapsed_ms", nullptr}});
        if (binary.empty())
            lost["state"] = "pending";
        else
            save(end, lost);
        return lost;
    }
    auto outcome = parse_json(read(end));
    for (auto &[key, value] : identity.items())
        if (outcome.at(key) != value)
            throw std::runtime_error("attempt identity mismatch");
    if (outcome.at("state") == "completed" ||
        (lock.at("profile") == "hypergraph" && outcome.at("state") == "stopped")) {
        if (outcome.contains("evidence_sha256") &&
            outcome.at("evidence_sha256").get<std::string>() !=
                digest(read(dir / "output/evidence.json", 65536)))
            throw std::runtime_error("corrupt attempt evidence at " + dir.string());
        auto result = read(dir / "output/result.json", 65536);
        auto parsed = parse_json(result);
        if (outcome.at("result_sha256").get<std::string>() != digest(result) ||
            parsed.at("value") != outcome.at("value") ||
            parsed.at("attempt_id") != identity.at("attempt_id") ||
            parsed.at("run_id") != identity.at("run_id"))
            throw std::runtime_error("corrupt accepted result at " + dir.string());
    } else if (outcome.at("state") != "failed")
        throw std::runtime_error("invalid terminal state");
    return outcome;
}
bool reconcile(const fs::path &root, const Json &lock, const fs::path &binary) {
    const auto &execution = lock.at("recipe").at("execution");
    int limit = execution.value("max_attempts", 1),
        timeout = execution.at("budget_per_run").at("wall_seconds");
    int started = 0, completed = 0, retried = 0, failed = 0, errors = 0, stopped = 0;
    auto runs = Json::array(), attempts = Json::array();
    std::cout << lock.at("jobs").size() << " planned jobs" << std::endl;
    for (auto job : lock.at("jobs")) {
        auto run = job.at("run_id").get<std::string>();
        job["state"] = "pending";
        for (int n = 1; n <= limit; ++n) {
            auto relative = fs::path("runs") / run / "attempts" / std::to_string(n);
            auto identity = attempt_identity(lock, job, n);
            if (n < limit && fs::exists(root / relative.parent_path() / std::to_string(n + 1)) &&
                !fs::exists(root / relative / "outcome.json"))
                throw std::runtime_error("gap in attempt journal");
            auto a = attempt(root / relative, binary, identity,
                             lock.at("models").at(job.at("model_sha256").get<std::string>()),
                             timeout, lock);
            if (a.is_null())
                break;
            started += (n == 1);
            retried += (n == 2);
            a["path"] = relative.string();
            a["selected"] = a.at("state") == "completed";
            attempts.push_back(a);
            if (a.at("state") == "pending")
                break;
            if (a.at("selected") == true) {
                job["state"] = "completed";
                job["value"] = a.at("value");
                job["source"] = relative.string();
                ++completed;
                break;
            }
            if (a.at("state") == "stopped") {
                job["state"] = "stopped";
                ++stopped;
                break;
            }
            ++errors;
            // Only a crashed child or interrupted coordinator is eligible to retry.
            if (n == limit ||
                (a.at("reason") != "worker_signal" && a.at("reason") != "interrupted")) {
                job["state"] = "failed";
                ++failed;
                break;
            }
        }
        runs.push_back(job);
    }
    auto pending = runs.size() - completed - failed - stopped;
    Json summary = {{"protocol", 1},
                    {"campaign_id", lock.at("campaign_id")},
                    {"study_sha256", lock.at("study_sha256")},
                    {"planned", runs.size()},
                    {"started", started},
                    {"completed", completed},
                    {"failed", failed},
                    {"pending", pending},
                    {"retried", retried},
                    {"failed_attempts", errors},
                    {"runs", runs},
                    {"attempts", attempts}};
    if (lock.at("profile") != "external") {
        if (lock.contains("restore"))
            summary["restore"] = lock.at("restore");
        summary["backend"] = execution.at("backend");
        if (lock.at("profile") == "hypergraph") {
            summary["stopped"] = stopped;
            hypergraph::summarize(root, summary);
        } else if (lock.at("profile") == "field")
            field::summarize(root, summary);
        else
            life::summarize(root, summary);
    }
    index(root / "catalog.sqlite", summary);
    render(root, lock, summary);
    std::cout << completed << " completed, " << failed << " failed, " << pending << " pending, "
              << stopped << " stopped, " << attempts.size() << " attempts\n"
              << (root / "reports/summary.md").string() << '\n';
    return failed == 0 && pending == 0 && stopped == 0;
}
} // namespace

static bool create(const std::string &source, Json lock, const fs::path &root,
                   const fs::path &binary, const fs::path &parent = {}) {

    lock["binary_sha256"] = binary_id(binary);
    lock["recipe_sha256"] = digest(source);
    std::random_device rd;
    lock["campaign_id"] =
        digest(std::to_string(now_ms()) + "-" + std::to_string(rd()) + "-" + std::to_string(rd()));
    if (!fs::create_directories(root))
        throw std::runtime_error("expected a new campaign directory");
    Lease lease(root);
    publish(root / "study.yaml", source);
    if (lock.contains("restore")) {
        auto &restore = lock.at("restore");
        for (auto &[run, hash] : restore.at("hashes").items()) {
            auto rel = fs::path("runs") / run / "attempts/1";
            auto parent_rel = fs::path("runs") / restore.value("parent_run", run) / "attempts/1";
            auto bytes =
                read(parent / parent_rel / "output" / (restore.at("tick").dump() + extension(lock)),
                     16 * 1024 * 1024 + 28);
            if (digest(bytes) != hash.get<std::string>())
                throw std::runtime_error("snapshot changed during restore");
            publish(root / rel / ("restore" + extension(lock)), bytes);
        }
    }
    save(root / "study.lock.json", lock);
    return reconcile(fs::absolute(root), lock, fs::canonical(binary));
}
bool run(const fs::path &recipe, const fs::path &root, const fs::path &binary) {
    auto source = read(recipe);
    auto lock = compile(source);
    if (lock.at("profile") != "external")
        throw std::runtime_error("Native runs use the built-in worker, omit --engine");
    return create(source, lock, root, binary);
}
bool run_native(const fs::path &recipe, const fs::path &root, const fs::path &worker,
                const fs::path &parent, int tick, int edge_cap) {
    auto source = read(recipe);
    auto lock = compile(source);
    if (lock.at("profile") == "external")
        throw std::runtime_error("external study requires --engine");
    auto selected = select_worker(lock, worker);
    if (parent.empty())
        return create(source, lock, root, selected);
    Lease lease(parent);
    auto origin = open_lock(parent);
    if (origin.at("study_sha256") != lock.at("study_sha256"))
        throw std::runtime_error("parent study mismatch");
    Json extra = Json::object();
    if (edge_cap) {
        if (lock.at("profile") != "hypergraph" ||
            lock.at("recipe").at("model").at("parameters").at("rule") != "double_live")
            throw std::runtime_error("--edge-cap requires double_live");
        auto child = lock.at("recipe");
        auto &cap = child["model"]["parameters"]["edge_cap"];
        if (edge_cap <= cap)
            throw std::runtime_error("child edge cap must increase");
        extra = {{"parent_run", lock.at("jobs")[0].at("run_id")}, {"previous_cap", cap}};
        cap = edge_cap;
        source = child.dump(2) + "\n";
        lock = compile(source);
    }
    auto hashes = Json::object();
    const bool latest = tick == -1;
    if (latest && origin.at("profile") != "hypergraph")
        throw std::runtime_error("latest requires hypergraph checkpoint manifests");
    for (auto &job : origin.at("jobs")) {
        auto run = job.at("run_id").get<std::string>();
        auto dir = parent / "runs" / run / "attempts/1";
        auto &model = origin.at("models").at(job.at("model_sha256").get<std::string>());
        auto target = edge_cap ? lock.at("jobs")[0].at("run_id").get<std::string>() : run;
        if (latest) {
            // Validate the locked attempt and its input even if the worker never emitted evidence.
            auto parent_attempt =
                attempt(dir, {}, attempt_identity(origin, job, 1), model, 0, origin);
            if (parent_attempt.is_null())
                throw std::runtime_error("parent attempt never started");
            auto input = parse_json(read(dir / "input.json", 8 * 1024 * 1024));
            auto valid = hypergraph::checkpoints(dir / "output", input);
            if (valid.empty())
                throw std::runtime_error("no valid committed hypergraph checkpoint");
            auto &entry = valid.back();
            tick = entry.at("batch");
            hashes[target] = entry.at("sha256");
            extra["manifest_sha256"] = entry.at("manifest_sha256");
            extra["selection"] = "latest";
            extra["parent_attempt"] = entry.at("attempt_id");
            continue;
        }
        auto outcome = parse_json(read(dir / "outcome.json"));
        auto id = digest(origin.at("campaign_id").get<std::string>() + run + "1");
        if ((outcome.at("state") != "completed" &&
             !(lock.at("profile") == "hypergraph" && outcome.at("state") == "stopped")) ||
            outcome.at("attempt_id").get<std::string>() != id ||
            outcome.at("run_id") != job.at("run_id"))
            throw std::runtime_error("invalid parent attempt");
        auto trace = evidence(dir, outcome);
        auto &checkpoints = trace.at("checkpoints");
        if (std::find(checkpoints.begin(), checkpoints.end(), tick) == checkpoints.end())
            throw std::runtime_error("no checkpoint at tick " + std::to_string(tick));
        auto hash = trace.at("sha256").at(std::to_string(tick)).get<std::string>();
        if (origin.at("profile") == "hypergraph" && trace.contains("manifest_version")) {
            auto valid = hypergraph::checkpoints(
                dir / "output", parse_json(read(dir / "input.json", 8 * 1024 * 1024)));
            if (std::none_of(valid.begin(), valid.end(), [&](auto &e) {
                    return e.at("batch") == tick && e.at("sha256") == hash;
                }))
                throw std::runtime_error("invalid requested checkpoint manifest");
        }
        auto bytes =
            read(dir / "output" / (std::to_string(tick) + extension(lock)), 16 * 1024 * 1024 + 28);
        if (digest(bytes) != hash)
            throw std::runtime_error("checkpoint digest mismatch");
        if (lock.at("profile") == "hypergraph")
            hypergraph::decode(model, tick, bytes);
        else if (lock.at("profile") == "field")
            field::decode(field::grid_of(model), tick, bytes);
        else
            life::decode(life::grid_of(model), tick, bytes);
        hashes[target] = hash;
    }
    lock["restore"] = {{"parent", origin.at("campaign_id")}, {"tick", tick}, {"hashes", hashes}};
    lock["restore"].update(extra);
    return create(source, lock, root, selected, parent);
}
bool resume(const fs::path &root, const fs::path &binary) {
    Lease lease(root);
    auto lock = open_lock(root);
    if (lock.at("profile") != "external")
        throw std::runtime_error("use restore for native campaigns");
    if (lock.at("binary_sha256").get<std::string>() != binary_id(binary))
        throw std::runtime_error("engine binary changed");
    return reconcile(fs::absolute(root), lock, fs::canonical(binary));
}
bool report(const fs::path &root) {
    Lease lease(root);
    return reconcile(fs::absolute(root), open_lock(root), {});
}
} // namespace biosphere
