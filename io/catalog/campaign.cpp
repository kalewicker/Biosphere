#include "core/prepared.hpp"
#include "core/evidence.hpp"
#include "engines/external/live.hpp"
#include "engines/field/field.hpp"
#include "engines/hypergraph/hypergraph.hpp"
#include "engines/lattice/fork.hpp"
#include "engines/lattice/life.hpp"
#include "io/catalog/catalog.hpp"
#include "io/storage/writer.hpp"
#include <algorithm>
#include <chrono>
#include <fcntl.h>
#include <iostream>
#include <map>
#include <random>
#include <set>
#ifdef _WIN32
#include "core/windows_process.hpp"
#else
#include <sys/file.h>
#include <sys/utsname.h>
#include <unistd.h>
#endif

namespace biosphere {
namespace {
using namespace std::chrono;
std::string extension(const Json &lock) {
    return lock.at("profile") == "hypergraph" ? ".hg"
           : lock.at("profile") == "field"    ? ".field"
                                              : ".life";
}
#ifdef _WIN32
using Lease = windows::Lease;
#else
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
#endif
auto now_ms() {
    return duration_cast<milliseconds>(system_clock::now().time_since_epoch()).count();
}
std::string binary_id(const fs::path &binary) {
#ifdef _WIN32
    if (fs::is_regular_file(binary) && binary.extension() == ".py")
        return digest("windows-python-isolated-v1:" + file_digest(windows::python()) + file_digest(binary));
    if (!fs::is_regular_file(binary) || binary.extension() != ".exe")
#else
    if (!fs::is_regular_file(binary) || access(binary.c_str(), X_OK) != 0)
#endif
        throw std::runtime_error("expected an executable file");
    return file_digest(binary);
}
void save(const fs::path &file, const Json &record) {
    if (fs::exists(file))
        throw std::runtime_error("refusing to replace " + file.string());
    publish(file, record.dump() + "\n");
}
Json open_lock(const fs::path &root, RecipeUse use = RecipeUse::historical) {
    auto original = read(root / "study.yaml", 8 * 1024 * 1024);
    auto lock = parse_json(read(root / "study.lock.json", 64 * 1024 * 1024));
    auto expected = lock.contains("fork")
                        ? life::fork_lock(parse_json(original))
                        : compile(original, use, lock.value("overrides", Json::object()));
    for (auto field : {"binary_sha256", "campaign_id"})
        expected[field] = lock.at(field);
    if (lock.contains("placement") && expected.at("profile") != "external") {
        verify_placement(lock);
        expected["placement"] = lock.at("placement");
    } else if (expected.at("recipe").at("execution").at("placement") != "require")
        throw std::runtime_error("missing placement receipt");
    if (lock.contains("segment_protocol"))
        expected["segment_protocol"] = 1;
    if (lock.contains("sample_protocol") && expected.at("profile") != "external")
        expected["sample_protocol"] = 1;
    if (lock.contains("checkpoint_protocol") &&
        (expected.at("profile") == "life" || expected.at("profile") == "field"))
        expected["checkpoint_protocol"] = 1;
    if (lock.contains("birth_protocol") && expected.at("profile") == "hypergraph" &&
        expected.at("recipe").at("model").at("parameters").at("rule") == "double_live")
        expected["birth_protocol"] = 2;
    expected["recipe_sha256"] = digest(original);
    if (!lock.contains("fork") && expected.at("profile") != "external" && lock.contains("restore"))
        expected["restore"] = lock.at("restore");
    if (lock.contains("external_restore") && expected.at("profile") == "external" &&
        expected.at("recipe").at("model").value("adapter_level", 1) >= 3)
        expected["external_restore"] = lock.at("external_restore");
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
struct QueueClock {
    steady_clock::time_point origin = steady_clock::now();
    std::string first_attempt;
};
std::pair<Json, Json> attempt_inputs(const fs::path &dir, const Json &identity, const Json &model,
                                     const Json &lock) {
    int level = model.value("adapter_level", 1);
    const bool live = level >= 2;
    auto input = identity, channel = identity;
    if (live)
        channel["adapter_level"] = input["adapter_level"] = level;
    if (lock.contains("external_restore")) {
        auto run = identity.at("run_id").get<std::string>();
        const auto &source = lock.at("external_restore").at("sources").at(run);
        auto pinned = dir.parent_path().parent_path() / "restore.bin";
        if (digest(read(pinned, 65536)) != source.at("sha256").get<std::string>())
            throw std::runtime_error("external restore input digest mismatch");
        channel["continuation"] = source;
        input["restore"] = {{"tick", source.at("tick")},
                            {"sha256", source.at("sha256")},
                            {"parent_attempt", source.at("attempt_id")}};
    }
    if (lock.at("profile") != "external") {
        auto backend = lock.contains("placement") ? lock.at("placement").at("backend")
                                                  : lock.at("recipe").at("execution").at("backend");
        if (lock.contains("placement")) {
            input["placement_sha256"] = lock.at("placement").at("sha256");
            input["device"] = lock.at("placement").at("device");
        }
        // Legacy CPU Life inputs omit the backend key.
        if (lock.at("profile") != "life" || backend != "cpu")
            input["backend"] = backend;
        if (lock.contains("fork")) {
            for (auto &job : lock.at("jobs"))
                if (job.at("run_id") == identity.at("run_id"))
                    input["branch"] = job.at("branch");
        }
        if (lock.contains("sample_protocol")) {
            input["sample_protocol"] = 1;
            if (lock.contains("restore") && lock.at("restore").contains("prefixes"))
                input["prefix_sha256"] = digest(lock.at("restore").at("prefixes")
                                                    .at(identity.at("run_id").get<std::string>()).dump());
        }
        if (lock.contains("checkpoint_protocol"))
            input["checkpoint_protocol"] = lock.at("checkpoint_protocol");
        if (lock.contains("birth_protocol")) {
            input["birth_protocol"] = 2;
            if (lock.contains("restore")) {
                auto &restore = lock.at("restore");
                if (restore.contains("parent_birth_sha256"))
                    input["parent_birth_sha256"] = restore.at("parent_birth_sha256")
                                                        .at(identity.at("run_id").get<std::string>());
                else
                    input["lineage_truncated"] = true;
            }
        }
        const auto &execution = lock.at("recipe").at("execution");
        if (execution.contains("cpu_threads"))
            input["cpu_threads"] = execution.at("cpu_threads");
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
    if (lock.at("profile") != "external" && input.contains("restore") &&
        digest(read(dir / ("restore" + extension(lock)), 16 * 1024 * 1024 + 28)) !=
            input.at("restore").at("sha256").get<std::string>())
        throw std::runtime_error("restore input digest mismatch");
    return {std::move(input), std::move(channel)};
}
Json attempt(const fs::path &dir, const fs::path &binary, const Json &identity, const Json &model,
             int timeout, const Json &lock, QueueClock *queue = nullptr,
             PreparedWorker *prepared = nullptr) {
    auto start = dir / "execution.json", end = dir / "outcome.json";
    int level = model.value("adapter_level", 1);
    const bool live = level >= 2;
    auto [input, channel] = attempt_inputs(dir, identity, model, lock);
    const bool native = lock.at("profile") != "external";
    auto command = [&]() -> Json {
        if (!channel.contains("continuation") || !channel.at("continuation").contains("patch") ||
            !fs::exists(dir / "command.json"))
            return nullptr;
        auto record = parse_json(read(dir / "command.json", 4096));
        auto &source = channel.at("continuation");
        if (record.at("patch") != source.at("patch") || record.at("tick") != source.at("tick"))
            throw std::runtime_error("external command mismatch");
        return record;
    };
    auto reserve = dir / "terminal.reserve";
    if (!fs::exists(start)) {
        if (fs::exists(end) || fs::exists(dir / "output") || fs::exists(dir / "logs"))
            throw std::runtime_error("missing attempt start record");
        if (binary.empty())
            return nullptr;
        auto execution = identity;
#ifdef __APPLE__
        if (prepared && prepared->pid > 0)
            execution["prepared_worker"] = "metal.v1";
#endif
        execution["started_ms"] = now_ms();
        execution["wall_seconds"] = timeout;
#ifdef _WIN32
        execution["host"] = "Windows x64";
#else
        struct utsname system{};
        if (uname(&system) == 0)
            execution["host"] =
                std::string(system.sysname) + " " + system.release + " " + system.machine;
#endif
        if (native) {
            execution["storage_policy"] = storage::policy();
            // Allocate real blocks before launching. Release them even if the
            // worker runs out of space before it can write terminal evidence.
            publish(reserve, std::string(512 * 1024, 'R'));
        }
        auto before = steady_clock::now();
        Json outcome;
        try {
            publish(dir / "input.json", input.dump() + "\n");
            save(start, execution);
            before = steady_clock::now();
            outcome = launch(binary, dir, timeout, lock.at("profile") == "field",
                             live ? &channel : nullptr, prepared);
            if (queue) {
                auto after = steady_clock::now();
                if (queue->first_attempt.empty())
                    queue->first_attempt = identity.at("attempt_id").get<std::string>();
                outcome["queue"] = {
                    {"session", queue->first_attempt},
                    {"dispatch_ns", duration_cast<nanoseconds>(before - queue->origin).count()},
                    {"service_ns", duration_cast<nanoseconds>(after - before).count()}};
            }
        } catch (...) {
            if (native)
                fs::remove(reserve);
            throw;
        }
        if (native) {
            fs::remove(reserve);
            if (outcome.at("reason") == "nonzero_exit") {
                if (outcome.at("code") == 75)
                    outcome["reason"] = "storage_pressure";
                if (outcome.at("code") == 74)
                    outcome["reason"] = "storage_exhausted";
            }
            auto receipt = dir / "output/writer.json";
            if (fs::exists(receipt))
                outcome["writer"] = parse_json(read(receipt, 4096));
        }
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
        if (!native && outcome.at("reason") == "missing_output") {
            outcome["reason"] = "invalid_output";
            outcome["detail"] = "missing_output";
        }
        outcome["ended_ms"] = now_ms();
        outcome.update(identity);
        if (auto record = command(); !record.is_null())
            outcome["command"] = record;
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
        if (live)
            lost["progress"] = external::receipt(external::read_progress(dir, channel));
        if (auto record = command(); !record.is_null())
            lost["command"] = record;
        if (binary.empty())
            lost["state"] = "pending";
        else {
            if (native && execution.contains("storage_policy"))
                fs::remove(reserve);
            save(end, lost);
        }
        return lost;
    }
    auto outcome = parse_json(read(end));
    if (live) {
        auto progress = external::receipt(external::read_progress(dir, channel));
        auto record = command();
        if (record != outcome.value("command", Json(nullptr)) ||
            (!progress.is_null() && progress.value("command", Json(nullptr)) != record))
            throw std::runtime_error("external command receipt mismatch");
        if (progress != outcome.at("progress") ||
            (outcome.at("state") == "completed" &&
             (progress.is_null() || progress.at("latest").at("tick") != progress.at("latest").at("total"))))
            throw std::runtime_error("external progress receipt mismatch");
    }
    for (auto &[key, value] : identity.items())
        if (outcome.at(key) != value)
            throw std::runtime_error("attempt identity mismatch");
    if (outcome.at("state") == "completed" ||
        (lock.at("profile") == "hypergraph" && outcome.at("state") == "stopped")) {
        if (outcome.contains("evidence_sha256") &&
            outcome.at("evidence_sha256").get<std::string>() !=
                digest(read(dir / "output/evidence.json", evidence_limit(lock.at("profile") == "field"))))
            throw std::runtime_error("corrupt attempt evidence at " + dir.string());
        auto result = read(dir / "output/result.json", 65536);
        auto parsed = parse_json(result);
        if (outcome.at("result_sha256").get<std::string>() != digest(result) ||
            parsed.at("value") != outcome.at("value") ||
            parsed.at("attempt_id") != identity.at("attempt_id") ||
            parsed.at("run_id") != identity.at("run_id"))
            throw std::runtime_error("corrupt accepted result at " + dir.string());
    } else if (level >= 3 && outcome.at("state") == "stopped" && outcome.at("reason") == "paused") {
        if (outcome.at("progress").is_null())
            throw std::runtime_error("paused without checkpoint");
    } else if (outcome.at("state") != "failed")
        throw std::runtime_error("invalid terminal state");
    return outcome;
}
checkpoint::Format format_of(const Json &lock) {
    return lock.at("profile") == "hypergraph" ? checkpoint::Format::graph
           : lock.at("profile") == "field"    ? checkpoint::Format::field
                                              : checkpoint::Format::life;
}

Json generations(const fs::path &dir, const Json &origin) {
    auto input = parse_json(read(dir / "input.json", 8 * 1024 * 1024));
    return checkpoint::verified(dir / "output", input, format_of(origin));
}

int position(const Json &entry) {
    return entry.at(entry.contains("batch") ? "batch" : "step").get<int>();
}

// A restored attempt owns the boundary observation. Only the strict parent
// prefix is inherited. A fork starts a new series at the intervention.
Json inherited(const Json &lock, const std::string &run) {
    if (lock.contains("restore") && lock.at("restore").contains("prefixes"))
        return lock.at("restore").at("prefixes").at(run);
    return Json::array();
}

std::string checked_manifest(const fs::path &dir, const Json &entry) {
    auto marker = dir / "output" / (std::to_string(position(entry)) + ".manifest.json");
    auto limit = entry.at("schema") == "BSGRAY01"
                     ? storage::field_manifest_bytes(checkpoint::max_grid_steps)
                     : 4096 + 35 * 4096;
    auto bytes = read(marker, limit);
    if (digest(bytes) != entry.at("manifest_sha256").get<std::string>())
        throw std::runtime_error("measurement manifest changed");
    return bytes;
}

Json local_samples(const fs::path &dir, const Json &entry) {
    return parse_json(checked_manifest(dir, entry)).at("samples");
}

const char *sample_series(const Json &lock) {
    if (lock.at("profile") == "life")
        return "counts";
    return lock.at("profile") == "field" ? "centers" : "live_counts";
}

bool agrees(const Json &lock, const Json &trace, const Json &entry) {
    if (!lock.contains("sample_protocol"))
        return true;
    auto length = position(entry) - trace.at("start").get<int>() + 1;
    const auto &values = trace.at(sample_series(lock));
    if (length <= 0 || static_cast<size_t>(length) > values.size())
        return false;
    if (static_cast<size_t>(length) == values.size())
        return digest(values.dump()) == entry.at("sample_sha256").get<std::string>();
    return digest(Json(values.begin(), values.begin() + length).dump()) ==
           entry.at("sample_sha256").get<std::string>();
}

void measure(const fs::path &root, const Json &lock, Json &summary) {
    auto &streams = summary["sample_streams"] = Json::array();
    const auto *series = sample_series(lock);
    size_t selected = 0;
    for (const auto &attempt : summary.at("attempts")) {
        auto dir = root / attempt.at("path").get<std::string>();
        Json other;
        const Json *trace = nullptr;
        if (attempt.at("selected") == true && lock.at("profile") != "hypergraph") {
            trace = &summary.at(lock.at("profile").get<std::string>()).at(selected++);
            if (trace->at("run_id") != attempt.at("run_id"))
                throw std::runtime_error("measurement trace identity mismatch");
        } else if (attempt.at("state") == "completed" || attempt.at("state") == "stopped") {
            other = evidence(dir, attempt);
            trace = &other;
        }
        const Json *latest = nullptr;
        for (const auto &entry : summary.at("checkpoints")) {
            if (entry.at("attempt_id") != attempt.at("attempt_id"))
                continue;
            if (trace && !agrees(lock, *trace, entry))
                throw std::runtime_error("committed observations disagree with evidence");
            if (!latest || position(entry) > position(*latest))
                latest = &entry;
        }
        if (!latest)
            continue;
        // catalog() already decoded the manifest and agrees() checked
        // every prefix commitment. Recheck the bytes for replacement, then
        // reuse the sealed trace only when the final prefix covers it all.
        Json local;
        if (trace) {
            int count = position(*latest) - trace->at("start").get<int>() + 1;
            if (static_cast<size_t>(count) != trace->at(series).size())
                throw std::runtime_error("incomplete committed observations");
            checked_manifest(dir, *latest);
            local = trace->at(series);
        } else {
            local = local_samples(dir, *latest);
        }
        auto values = inherited(lock, attempt.at("run_id").get<std::string>());
        const auto split = values.size();
        if (!split)
            values = std::move(local);
        else
            values.insert(values.end(), local.begin(), local.end());
        int last = position(*latest);
        if (values.size() > static_cast<size_t>(last + 1))
            throw std::runtime_error("overlapping measurement prefix");
        streams.push_back({{"attempt_id", attempt.at("attempt_id")}, {"series", series},
                           {"first", last + 1 - static_cast<int>(values.size())}, {"last", last},
                           {"inherited", split}, {"manifest_sha256", latest->at("manifest_sha256")},
                           {"values", nullptr}});
        streams.back()["values"] = std::move(values);
    }
}

void require_commit(const fs::path &dir, const Json &origin, int tick, const Json &trace) {
    for (const auto &entry : generations(dir, origin))
        if (position(entry) == tick && entry.at("sha256") == trace.at("sha256").at(std::to_string(tick)) &&
            agrees(origin, trace, entry))
            return;
    throw std::runtime_error("invalid requested checkpoint manifest");
}

// One restore lock has one clock. Intersect verified generations across all
// paired treatments and seeds before copying any parent data.
int latest_common(const fs::path &parent, const Json &origin, Json &extra) {
    std::map<int, Json> candidates;
    for (const auto &job : origin.at("jobs")) {
        auto run = job.at("run_id").get<std::string>();
        auto dir = parent / "runs" / run / "attempts/1";
        auto &model = origin.at("models").at(job.at("model_sha256").get<std::string>());
        auto outcome = attempt(dir, {}, attempt_identity(origin, job, 1), model, 0, origin);
        if (outcome.is_null())
            throw std::runtime_error("parent attempt never started");
        Json trace;
        if (outcome.at("state") == "completed" || outcome.at("state") == "stopped")
            trace = evidence(dir, outcome);
        for (const auto &entry : generations(dir, origin)) {
            auto step = position(entry);
            if (!trace.is_null()) {
                const auto &saved = trace.at("checkpoints");
                if (std::find(saved.begin(), saved.end(), step) == saved.end() ||
                    trace.at("sha256").at(std::to_string(step)) != entry.at("sha256") ||
                    !agrees(origin, trace, entry))
                    continue;
            }
            candidates[step][run] = entry;
        }
    }
    for (auto it = candidates.rbegin(); it != candidates.rend(); ++it) {
        if (it->second.size() != origin.at("jobs").size())
            continue;
        extra["selection"] = "latest";
        extra["sources"] = it->second;
        if (it->second.size() == 1) {
            const Json entry = it->second.front();
            extra["manifest_sha256"] = entry.at("manifest_sha256");
            extra["parent_attempt"] = entry.at("attempt_id");
        }
        return it->first;
    }
    throw std::runtime_error("no valid committed checkpoint common to all runs");
}

bool retryable(const Json &a) {
    return a.at("state") == "failed" &&
           (a.at("reason") == "worker_signal" || a.at("reason") == "worker_exception" ||
            a.at("reason") == "interrupted");
}

// Reconciliation stops at the first terminal trial. Check the entire directory
// inventory first so a stray attempt cannot silently disappear from the index.
void check_roster(const fs::path &root, const Json &lock, int limit) {
    auto runs = root / "runs";
    if (fs::is_symlink(runs))
        throw std::runtime_error("unexpected link in attempt journal");
    if (!fs::exists(runs))
        return;
    std::set<std::string> planned;
    for (auto &job : lock.at("jobs"))
        planned.insert(job.at("run_id").get<std::string>());
    for (const auto &entry : fs::directory_iterator(runs)) {
        if (!entry.is_directory())
            continue;
        if (entry.is_symlink() || !planned.contains(entry.path().filename().string()))
            throw std::runtime_error("unexpected run in attempt journal");
        auto folder = entry.path() / "attempts";
        if (fs::is_symlink(folder))
            throw std::runtime_error("unexpected link in attempt journal");
        if (!fs::exists(folder))
            continue;
        std::set<std::string> ordinals;
        for (const auto &item : fs::directory_iterator(folder))
            if (item.is_directory())
                ordinals.insert(item.path().filename().string());
        if (ordinals.size() > static_cast<size_t>(limit))
            throw std::runtime_error("attempt budget exceeded");
        for (size_t n = 1; n <= ordinals.size(); ++n) {
            auto dir = folder / std::to_string(n);
            if (!ordinals.contains(std::to_string(n)) || fs::is_symlink(dir))
                throw std::runtime_error("gap in attempt journal");
        }
        for (size_t n = 1; n < ordinals.size(); ++n) {
            auto end = folder / std::to_string(n) / "outcome.json";
            if (!fs::exists(end))
                throw std::runtime_error("gap in attempt journal");
            if (!retryable(parse_json(read(end))))
                throw std::runtime_error("unexpected retry after terminal attempt");
        }
    }
}

bool reconcile(const fs::path &root, const Json &lock, const fs::path &binary,
               Json *inspection = nullptr, PreparedWorker *prepared = nullptr) {
    const auto &execution = lock.at("recipe").at("execution");
    int limit = execution.value("max_attempts", 1),
        timeout = execution.at("budget_per_run").at("wall_seconds");
    check_roster(root, lock, limit);
    int started = 0, completed = 0, retried = 0, failed = 0, errors = 0, stopped = 0;
    auto runs = Json::array(), attempts = Json::array();
    bool exhausted = false;
    if (!inspection)
        std::cout << lock.at("jobs").size() << " planned jobs" << std::endl;
    QueueClock clock;
    for (auto job : lock.at("jobs")) {
        auto run = job.at("run_id").get<std::string>();
        job["state"] = "pending";
        for (int n = 1; n <= limit; ++n) {
            auto relative = fs::path("runs") / run / "attempts" / std::to_string(n);
            auto identity = attempt_identity(lock, job, n);
            // Do not consume another ordinal on a full volume. A later
            // explicit resume may pick up the still-untouched jobs.
            bool fresh =
                !binary.empty() && !exhausted && !fs::exists(root / relative / "execution.json");
            auto a = attempt(root / relative, exhausted ? fs::path{} : binary, identity,
                             lock.at("models").at(job.at("model_sha256").get<std::string>()),
                             timeout, lock, execution.contains("queue_order") ? &clock : nullptr, prepared);
            if (a.is_null())
                break;
            if (fresh && a.at("reason") == "storage_exhausted")
                exhausted = true;
            started += (n == 1);
            retried += (n == 2);
            a["path"] = relative.generic_string();
            a["selected"] = a.at("state") == "completed";
            if (lock.at("profile") != "external" &&
                (a.at("state") == "failed" || a.at("state") == "pending") &&
                parse_json(read(root / relative / "execution.json")).contains("storage_policy")) {
                // Without a validated terminal trace no samples from this
                // attempt can enter an analysis, even if a file survived.
                auto start =
                    lock.contains("restore") ? lock.at("restore").at("tick").get<int>() : 0;
                a["observation_gap"] = {{"valid", false},
                                        {"first", start},
                                        {"last", execution.at("stop").at("at")},
                                        {"clock", execution.at("stop").at("clock")},
                                        {"reason", a.at("reason")}};
            }
            attempts.push_back(a);
            if (a.at("state") == "pending")
                break;
            if (a.at("selected") == true) {
                job["state"] = "completed";
                job["value"] = a.at("value");
                job["source"] = relative.generic_string();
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
            // An interrupted mutable child has an uncertain command outcome.
            // Never dispatch its edit again in a fresh worker.
            if (n == limit || !retryable(a) ||
                (lock.contains("external_restore") &&
                 lock.at("external_restore").at("sources").at(run).contains("patch"))) {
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
    if (lock.contains("overrides"))
        summary["overrides"] = lock.at("overrides");
    if (lock.at("profile") != "external") {
        if (lock.contains("restore"))
            summary["restore"] = lock.at("restore");
        summary["backend"] = execution.at("backend");
        if (lock.contains("placement")) {
            summary["placement"] = lock.at("placement");
            summary["backend"] = lock.at("placement").at("backend");
        }
        if (lock.at("profile") == "hypergraph") {
            summary["stopped"] = stopped;
            hypergraph::summarize(root, summary);
        } else if (lock.at("profile") == "field")
            field::summarize(root, summary);
        else {
            if (lock.contains("fork"))
                summary["fork"] = lock.at("fork");
            life::summarize(root, lock.at("recipe"), summary);
            if (lock.contains("fork"))
                life::compare_branches(root, summary);
        }
    }
    if (lock.at("profile") == "external" &&
        lock.at("recipe").at("model").value("adapter_level", 1) >= 3) {
        int level = lock.at("recipe").at("model").at("adapter_level");
        summary["stopped"] = stopped;
        summary["capabilities"] = external::capabilities(level);
        if (lock.contains("external_restore"))
            summary["restore"] = lock.at("external_restore");
        auto &entries = summary["checkpoints"] = Json::array();
        for (auto a : attempts) {
            if (a.at("progress").is_null())
                continue;
            a["adapter_level"] = level;
            auto journal = external::read_progress(root / a.at("path").get<std::string>(), a);
            for (const auto &point : journal.at("points"))
                entries.push_back({{"run_id", a.at("run_id")},
                                   {"attempt_id", a.at("attempt_id")},
                                   {"step", point.at("tick")},
                                   {"seq", point.at("seq")},
                                   {"sha256", point.at("sha256")},
                                   {"manifest_sha256", a.at("progress").at("sha256")}});
        }
    }
    if (lock.contains("checkpoint_protocol"))
        checkpoint::catalog(root, summary, format_of(lock));
    if (lock.contains("sample_protocol"))
        measure(root, lock, summary);
    if (inspection) {
        *inspection = std::move(summary);
        return !failed && !pending && !stopped;
    }
    // The attempt journal and committed checkpoints are authoritative. In
    // particular, a full volume may still reject the derived SQLite WAL
    // after the terminal reserve has been released and the outcome saved.
    try {
        std::future<Json> pages;
        if (lock.contains("segment_protocol")) {
            if (lock.at("profile") == "field" &&
                lock.at("recipe").at("execution").at("stop").at("at") >= 1024) {
                // The page writers and SQLite read the same sealed samples.
                // Neither mutates the shared summary until the writers join.
                pages = std::async(std::launch::async | std::launch::deferred, [&] {
                    return segment_evidence(root, lock, summary);
                });
            } else {
                summary["segments"] = segment_evidence(root, lock, summary);
            }
        }
        index(root / "catalog.sqlite", summary, nullptr, std::move(pages));
        render(root, lock, summary);
    } catch (const std::exception &error) {
        throw PublicationError(std::string("catalog or report publication failed: ") +
                               error.what() +
                               ". Resolve the storage error and run biosphere reindex " +
                               root.string());
    }
    std::cout << completed << " completed, " << failed << " failed, " << pending << " pending, "
              << stopped << " stopped, " << attempts.size() << " attempts\n"
              << (root / "reports/summary.md").string() << '\n';
    return failed == 0 && pending == 0 && stopped == 0;
}
} // namespace

static bool create(const std::string &source, Json lock, const fs::path &root,
                   const fs::path &binary, const fs::path &parent = {},
                   const std::string *pinned = nullptr, PreparedWorker *prepared = nullptr) {

    if (lock.at("profile") == "life" || lock.at("profile") == "field")
        lock["checkpoint_protocol"] = 1;
    if (lock.at("profile") == "hypergraph" &&
        lock.at("recipe").at("model").at("parameters").at("rule") == "double_live")
        lock["birth_protocol"] = 2;
    if (lock.at("profile") != "external")
        lock["sample_protocol"] = 1;
    lock["segment_protocol"] = 1;
    lock["binary_sha256"] = binary_id(binary);
    if (lock.contains("placement"))
        verify_placement(lock);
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
            auto bytes = pinned ? *pinned
                                : read(parent / parent_rel / "output" /
                                           (restore.at("tick").dump() + extension(lock)),
                                       16 * 1024 * 1024 + 28);
            if (digest(bytes) != hash.get<std::string>())
                throw std::runtime_error("snapshot changed during restore");
            publish(root / rel / ("restore" + extension(lock)), bytes);
        }
    }
    if (lock.contains("external_restore")) {
        for (auto &[run, entry] : lock.at("external_restore").at("sources").items()) {
            auto path = parent / "runs" / run / "attempts" / entry.at("ordinal").dump() / "states" /
                        (entry.at("seq").dump() + ".bin");
            auto bytes = read(path, 65536);
            if (digest(bytes) != entry.at("sha256").get<std::string>())
                throw std::runtime_error("external checkpoint changed during restore");
            publish(root / "runs" / run / "restore.bin", bytes);
        }
    }
    save(root / "study.lock.json", lock);
#ifdef __APPLE__
    if (prepared)
        prepared->lease = lease.fd;
#endif
    return reconcile(fs::absolute(root), lock, fs::canonical(binary), nullptr, prepared);
}
bool fork_life(const fs::path &parent, const fs::path &plan_file, const fs::path &root,
               const fs::path &worker) {
    Lease lease(parent);
    auto origin = open_lock(parent);
    if (origin.at("profile") != "life" || origin.contains("fork"))
        throw std::runtime_error("choose a Life campaign before intervention");
    auto plan = parse_json(read(plan_file, 512 * 1024));
    const bool multi = plan.at("version") == 2;
    auto recipe = origin.at("recipe");
    int stop = recipe.at("execution").at("stop").at("at");
    life::validate_plan(plan, life::grid_of(recipe.at("model")), stop);
    auto &jobs = origin.at("jobs");
    auto selected = std::find_if(jobs.begin(), jobs.end(), [&](auto &j) {
        return j.at("treatment") == plan.at("treatment") && j.at("seed") == plan.at("seed");
    });
    if (selected == jobs.end())
        throw std::runtime_error("unknown parent treatment or seed");
    auto run = selected->at("run_id").get<std::string>();
    auto dir = parent / "runs" / run / "attempts/1";
    auto &model = origin.at("models").at(selected->at("model_sha256").get<std::string>());
    auto outcome = attempt(dir, {}, attempt_identity(origin, *selected, 1), model, 0, origin);
    if (outcome.is_null() || outcome.at("state") != "completed")
        throw std::runtime_error("fork requires a completed parent run");
    auto trace = evidence(dir, outcome);
    int tick = plan.at("tick");
    auto &saved = trace.at("checkpoints");
    if (std::find(saved.begin(), saved.end(), tick) == saved.end())
        throw std::runtime_error("no committed checkpoint at tick " + std::to_string(tick));
    if (origin.contains("checkpoint_protocol"))
        require_commit(dir, origin, tick, trace);
    auto grid = life::grid_of(model);
    auto hashes = Json::object();
    for (auto &[key, hash] : trace.at("sha256").items()) {
        int t = std::stoi(key);
        if (t < tick)
            continue;
        auto raw = read(dir / "output" / (key + ".life"), grid.size() + 28);
        if (digest(raw) != hash.get<std::string>())
            throw std::runtime_error("corrupt parent frame at " + key);
        hashes[key] = hash;
        if (t == tick) {
            auto cells = life::decode(grid, tick, raw);
            if (multi) {
                life::verify_region(plan, grid, cells);
                continue;
            }
            auto offset = plan.at("y").get<size_t>() * grid.width + plan.at("x").get<size_t>();
            if (cells.at(offset) != plan.at("expected"))
                throw std::runtime_error("cell precondition failed at fork checkpoint");
        }
    }
    Json counts = Json::array();
    for (int t = tick; t <= stop; ++t)
        counts.push_back(trace.at("counts").at(t - trace.at("start").get<int>()));
    Json reference = {{"campaign", origin.at("campaign_id")},
                      {"run", run},
                      {"attempt", outcome.at("attempt_id")},
                      {"checkpoint_sha256", hashes.at(std::to_string(tick))},
                      {"counts", counts},
                      {"sha256", hashes},
                      {"evidence_sha256", outcome.at("evidence_sha256")},
                      {"binary_sha256", origin.at("binary_sha256")}};
    recipe["model"] = model;
    recipe["replication"]["seeds"] = Json::array({plan.at("seed")});
    recipe["study"]["id"] = "life_cell_fork";
    recipe["study"]["mode"] = "diagnostic";
    recipe["study"]["question"] = "How does one cell edit change the Life trajectory?";
    recipe["treatments"] = Json::array();
    for (auto role : {"control", "sham", "intervention"})
        recipe["treatments"].push_back(
            {{"id", role},
             {"set", {{"/model/parameters/boundary", model.at("parameters").at("boundary")}}}});
    recipe["analysis"]["compare"] = {"control", "sham", "intervention"};
    for (auto &obs : recipe["record"]["observations"])
        obs["every"] = 1;
    if (multi) {
        recipe["study"]["id"] = "life_region_fork";
        recipe["study"]["question"] = "How does a region edit change the Life trajectory?";
    }
    Json source = {{multi ? "life_fork_v2" : "life_fork_v1", plan},
                   {"study", recipe}, {"reference", reference}};
    auto lock = life::fork_lock(source);
    if (origin.contains("placement"))
        lock["placement"] = origin.at("placement");
    auto provider = select_worker(lock, worker);
    return create(source.dump() + "\n", lock, root, provider, parent);
}

bool replay_fork(const fs::path &parent, const fs::path &root, const fs::path &worker) {
    Lease lease(parent);
    auto origin = open_lock(parent);
    if (!origin.contains("fork"))
        throw std::runtime_error("replay requires a Life fork campaign");
    auto source = parse_json(read(parent / "study.yaml", 8 * 1024 * 1024));
    Json previous;
    if (!reconcile(parent, origin, {}, &previous))
        throw std::runtime_error("replay requires three complete branches");
    source["replay_of"] = origin.at("campaign_id");
    for (auto &trace : previous.at("life"))
        source["replay_digests"][trace.at("run_id").get<std::string>()] =
            life::trajectory_digest(trace);
    auto lock = life::fork_lock(source);
    auto pinned = parent / "runs" / origin.at("jobs")[0].at("run_id").get<std::string>() /
                  "attempts/1/restore.life";
    auto raw = read(pinned, 16 * 1024 * 1024 + 28);
    if (digest(raw) != source.at("reference").at("checkpoint_sha256").get<std::string>())
        throw std::runtime_error("corrupt pinned fork checkpoint");
    if (origin.contains("placement"))
        lock["placement"] = origin.at("placement");
    auto selected = select_worker(lock, worker);
    return create(source.dump() + "\n", lock, root, selected, parent, &raw);
}

bool run(const fs::path &recipe, const fs::path &root, const fs::path &binary,
         const Json &overrides) {
    auto source = read(recipe);
    auto lock = compile(source, RecipeUse::study, overrides);
    if (lock.at("profile") != "external")
        throw std::runtime_error("Native runs use the built-in worker, omit --engine");
    return create(source, lock, root, binary);
}
bool run_native(const fs::path &recipe, const fs::path &root, const fs::path &worker,
                const fs::path &parent, int tick, int edge_cap, const Json &overrides,
                const Json &placement) {
    if (parent.empty()) {
        auto source = read(recipe);
        auto lock = compile(source, RecipeUse::study, overrides);
        if (lock.at("profile") == "external")
            throw std::runtime_error("external study requires --engine");
        if (!placement.is_null())
            lock["placement"] = placement;
        PreparedWorker prepared;
        auto selected = select_worker(lock, worker, &prepared);
        return create(source, lock, root, selected, {}, nullptr, &prepared);
    }
    Lease lease(parent);
    auto origin = open_lock(parent);
    auto source = read(recipe);
    auto lock = compile(source, RecipeUse::study, origin.value("overrides", Json::object()));
    if (lock.at("profile") == "external")
        throw std::runtime_error("external study requires --engine");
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
    // A strict restore is a new campaign on the explicitly requested backend.
    // Record its predecessor so a replacement build is visible in the lineage.
    if (origin.contains("placement") && origin.at("placement").at("policy") != "require")
        lock["placement"] = origin.at("placement");
    PreparedWorker prepared;
    auto selected = select_worker(lock, worker, &prepared);
    if (origin.contains("placement") &&
        origin.at("placement").at("device") != lock.at("placement").at("device"))
        throw std::runtime_error("pinned device mismatch");
    extra["parent_binary_sha256"] = origin.at("binary_sha256");
    auto hashes = Json::object();
    const bool latest = tick == -1;
    if (latest)
        tick = latest_common(parent, origin, extra);
    for (auto &job : origin.at("jobs")) {
        auto run = job.at("run_id").get<std::string>();
        auto dir = parent / "runs" / run / "attempts/1";
        auto &model = origin.at("models").at(job.at("model_sha256").get<std::string>());
        auto target = edge_cap ? lock.at("jobs")[0].at("run_id").get<std::string>() : run;
        auto inherit = [&] {
            if (origin.contains("sample_protocol") || origin.contains("birth_protocol")) {
                auto entries = generations(dir, origin);
                auto entry = std::find_if(entries.begin(), entries.end(),
                                          [tick](const Json &e) { return position(e) == tick; });
                if (entry == entries.end() ||
                    (origin.contains("birth_protocol") && entry->value("version", 0) != 2))
                    throw std::runtime_error("invalid requested checkpoint manifest");
                if (latest && entry->at("manifest_sha256") !=
                                  extra.at("sources").at(run).at("manifest_sha256"))
                    throw std::runtime_error("checkpoint changed during selection");
                if (origin.contains("sample_protocol")) {
                    auto prefix = inherited(origin, run);
                    auto local = local_samples(dir, *entry);
                    prefix.insert(prefix.end(), local.begin(), local.end() - 1);
                    extra["prefixes"][target] = std::move(prefix);
                    extra["sample_manifests"][target] = entry->at("manifest_sha256");
                }
                if (origin.contains("birth_protocol") && entry->at("lineage") == "complete")
                    extra["parent_birth_sha256"][target] = entry->at("birth_sha256");
            }
        };
        if (latest) {
            inherit();
            hashes[target] = extra.at("sources").at(run).at("sha256");
            continue;
        }
        auto outcome = attempt(dir, {}, attempt_identity(origin, job, 1), model, 0, origin);
        if (outcome.is_null() ||
            (outcome.at("state") != "completed" &&
             !(lock.at("profile") == "hypergraph" && outcome.at("state") == "stopped")))
            throw std::runtime_error("invalid parent attempt");
        auto trace = evidence(dir, outcome);
        auto &checkpoints = trace.at("checkpoints");
        if (std::find(checkpoints.begin(), checkpoints.end(), tick) == checkpoints.end())
            throw std::runtime_error("no checkpoint at tick " + std::to_string(tick));
        auto hash = trace.at("sha256").at(std::to_string(tick)).get<std::string>();
        if (origin.at("profile") == "hypergraph" && trace.contains("manifest_version"))
            require_commit(dir, origin, tick, trace);
        auto bytes =
            read(dir / "output" / (std::to_string(tick) + extension(lock)), 16 * 1024 * 1024 + 28);
        if (digest(bytes) != hash)
            throw std::runtime_error("checkpoint digest mismatch");
        if (origin.contains("checkpoint_protocol"))
            require_commit(dir, origin, tick, trace);
        if (lock.at("profile") == "hypergraph")
            hypergraph::decode(model, tick, bytes);
        else if (lock.at("profile") == "field")
            field::decode(field::grid_of(model), tick, bytes);
        else
            life::decode(life::grid_of(model), tick, bytes);
        inherit();
        hashes[target] = hash;
    }
    lock["restore"] = {{"parent", origin.at("campaign_id")}, {"tick", tick}, {"hashes", hashes}};
    lock["restore"].update(extra);
    return create(source, lock, root, selected, parent, nullptr, &prepared);
}
bool resume_native(const fs::path &root, const fs::path &directory) {
    Lease lease(root);
    auto lock = open_lock(root, RecipeUse::study);
    if (lock.at("profile") == "external")
        throw std::runtime_error("external resume requires --engine");
    // Preflight legacy campaigns without extending their historical input schema.
    const bool legacy = !lock.contains("placement");
    PreparedWorker prepared;
#ifdef __APPLE__
    prepared.lease = lease.fd;
#endif
    auto worker = select_worker(lock, directory, &prepared);
    if (legacy)
        lock.erase("placement");
    if (binary_id(worker) != lock.at("binary_sha256").get<std::string>())
        throw std::runtime_error("native worker changed");
    // Reconcile committed attempts and run only untouched jobs. An interrupted
    // native attempt consumes its ordinal. Checkpoint continuation is a child.
    return reconcile(fs::absolute(root), lock, fs::canonical(worker), nullptr, &prepared);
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
Json journal(const fs::path &root, bool logical) {
    // Use the same roster and attempt validation as recovery, without publishing
    // derived files or closing an interrupted attempt.
    Lease lease(root);
    auto lock = open_lock(root);
    Json summary;
    reconcile(fs::absolute(root), lock, {}, &summary);
    Json entries = Json::array();
    for (const auto &attempt : summary.at("attempts")) {
        auto dir = root / attempt.at("path").get<std::string>();
        auto start = parse_json(read(dir / "execution.json"));
        if (logical) {
            // Attempt IDs, wall times and artifact hashes are instance-specific.
            Json row = {{"wall_seconds", start.at("wall_seconds")}};
            for (const auto key : {"run_id", "seed", "ordinal", "binary_sha256", "state", "reason",
                                   "detail", "code", "selected", "value", "observation_gap"})
                if (attempt.contains(key))
                    row[key] = attempt.at(key);
            entries.push_back(std::move(row));
        } else {
            Json outcome;
            if (attempt.at("state") != "pending")
                outcome = parse_json(read(dir / "outcome.json"));
            entries.push_back({{"execution", start}, {"outcome", outcome},
                               {"selected", attempt.at("selected")}});
        }
    }
    Json result = {{"study_sha256", lock.at("study_sha256")}, {"jobs", lock.at("jobs")},
                   {"overrides", lock.value("overrides", Json::object())},
                   {"logical", logical}, {"entries", std::move(entries)}};
    if (!logical)
        result["campaign_id"] = lock.at("campaign_id");
    return result;
}

Json observations(const fs::path &root, bool replay) {
    const auto lock = open_lock(root);
    if (!lock.contains("sample_protocol") || !lock.contains("segment_protocol"))
        throw std::runtime_error("observe requires a native campaign with committed samples and segments");
    Json summary;
    reconcile(fs::absolute(root), lock, {}, &summary);
    return instruments(root, lock, summary, replay);
}

Json progress(const fs::path &root, bool samples) {
    auto lock = open_lock(root);
    const bool native = lock.at("profile") != "external";
    if (native && !samples)
        throw std::runtime_error("progress requires an external campaign");
    auto &recipe = lock.at("recipe");
    int level = recipe.at("model").value("adapter_level", 1);
    Json result = {{"campaign_id", lock.at("campaign_id")},
                   {"adapter_level", level},
                   {"available", level >= 2},
                   {"capabilities", external::capabilities(level)},
                   {"attempts", Json::array()}};
    if (native) {
        result = {{"campaign_id", lock.at("campaign_id")}, {"profile", lock.at("profile")},
                  {"available", lock.contains("sample_protocol")}, {"attempts", Json::array()}};
    }
    if (!result.at("available").get<bool>())
        return result;
    int limit = recipe.at("execution").value("max_attempts", 1);
    check_roster(root, lock, limit);
    for (const auto &job : lock.at("jobs")) {
        for (int n = 1; n <= limit; ++n) {
            auto dir = root / "runs" / job.at("run_id").get<std::string>() / "attempts" /
                       std::to_string(n);
            if (!fs::exists(dir / "execution.json"))
                break;
            auto identity = attempt_identity(lock, job, n);
            if (native) {
                auto &model = lock.at("models").at(job.at("model_sha256").get<std::string>());
                auto input = attempt_inputs(dir, identity, model, lock).first;
                if (read(dir / "input.json", 8 * 1024 * 1024) != input.dump() + "\n")
                    throw std::runtime_error("native preview input mismatch");
                bool sealed = fs::exists(dir / "outcome.json");
                auto valid = checkpoint::verified(dir / "output", input, format_of(lock));
                Json points = Json::array();
                if (!valid.empty()) {
                    auto values = local_samples(dir, valid.back());
                    auto start = position(valid.back()) + 1 - int(values.size());
                    for (auto &value : values)
                        points.push_back({{"seq", points.size() + 1}, {"tick", start++},
                                          {"total", input.at("stop")}, {"value", value}});
                }
                // Live references come from committed generations. Once sealed, include
                // retained observation frames between checkpoints as well.
                Json frames = Json::object();
                for (const auto &entry : valid)
                    frames[std::to_string(position(entry))] = entry.at("sha256");
                if (sealed) {
                    auto outcome = attempt(dir, {}, identity, model, 0, lock);
                    if (outcome.at("state") == "completed" || outcome.at("state") == "stopped") {
                        auto trace = evidence(dir, outcome);
                        auto key = lock.at("profile") == "hypergraph" ? "checkpoints" : "frames";
                        for (const auto &tick : trace.at(key)) {
                            auto name = std::to_string(tick.get<int>());
                            const auto &hash = trace.at("sha256").at(name);
                            if (frames.contains(name) && frames.at(name) != hash)
                                throw std::runtime_error("checkpoint and frame digest disagree");
                            frames[name] = hash;
                        }
                    }
                }
                result["attempts"].push_back(
                    {{"run_id", identity.at("run_id")}, {"attempt_id", identity.at("attempt_id")},
                     {"ordinal", n}, {"sealed", sealed}, {"points", std::move(points)},
                     {"frames", std::move(frames)}, {"seed", job.at("seed")},
                     {"treatment", job.at("treatment")}});
                continue;
            }
            identity["adapter_level"] = level;
            // Read the terminal marker first. If absent this is only a live preview.
            bool sealed = fs::exists(dir / "outcome.json");
            auto journal = external::read_progress(dir, identity);
            auto preview = external::receipt(journal);
            if (sealed) {
                auto outcome = parse_json(read(dir / "outcome.json"));
                if (outcome.at("attempt_id") != identity.at("attempt_id") ||
                    outcome.at("progress") != preview)
                    throw std::runtime_error("external progress receipt mismatch");
            }
            result["attempts"].push_back({{"run_id", identity.at("run_id")},
                                          {"attempt_id", identity.at("attempt_id")},
                                          {"ordinal", n}, {"sealed", sealed}, {"progress", preview}});
            if (samples)
                result["attempts"].back()["points"] = journal.at("points");
        }
    }
    return result;
}
Json pause_external(const fs::path &root) {
    auto status = progress(root);
    if (!status.at("capabilities").at("pause").get<bool>())
        throw std::runtime_error("external pause unavailable");
    for (auto &a : status.at("attempts")) {
        if (!a.at("sealed").get<bool>()) {
            auto dir = root / "runs" / a.at("run_id").get<std::string>() / "attempts" /
                       a.at("ordinal").dump();
            publish(dir / "pause.request", a.at("attempt_id").dump() + "\n");
            return {{"requested", true}, {"attempt_id", a.at("attempt_id")}};
        }
    }
    throw std::runtime_error("no active external attempt");
}

Json inspect_external(const fs::path &root, int tick) {
    auto status = progress(root);
    int level = status.at("adapter_level");
    if (level < 4)
        throw std::runtime_error("external inspection unavailable");
    Json views = Json::array();
    for (auto a : status.at("attempts")) {
        if (a.at("progress").is_null())
            continue;
        a["adapter_level"] = level;
        auto dir =
            root / "runs" / a.at("run_id").get<std::string>() / "attempts" / a.at("ordinal").dump();
        auto journal = external::read_progress(dir, a);
        for (const auto &point : journal.at("points")) {
            if ((tick == -1 && point == journal.at("points").back()) || point.at("tick") == tick)
                views.push_back({{"run_id", a.at("run_id")},
                                 {"attempt_id", a.at("attempt_id")},
                                 {"tick", point.at("tick")},
                                 {"view", point.at("view")},
                                 {"sha256", point.at("sha256")}});
        }
    }
    if (views.empty())
        throw std::runtime_error("no external state view at requested tick");
    return views;
}

bool restore_external(const fs::path &parent, int tick, const fs::path &root,
                      const fs::path &binary, const Json &patch) {
    Lease lease(parent);
    auto origin = open_lock(parent);
    int level = origin.at("recipe").at("model").value("adapter_level", 1);
    if (level < 3 || origin.at("profile") != "external")
        throw std::runtime_error("external restore unavailable");
    if (!patch.is_null() && level < 5)
        throw std::runtime_error("external patch unavailable");
    if (binary_id(binary) != origin.at("binary_sha256").get<std::string>())
        throw std::runtime_error("engine binary changed");
    Json summary;
    reconcile(fs::absolute(parent), origin, {}, &summary);
    std::map<int, Json> candidates;
    for (auto a : summary.at("attempts")) {
        if (a.at("progress").is_null())
            continue;
        a["adapter_level"] = level;
        auto journal = external::read_progress(parent / a.at("path").get<std::string>(), a);
        auto run = a.at("run_id").get<std::string>();
        for (auto point : journal.at("points")) {
            int step = point.at("tick");
            if (tick < 0 || tick == step) {
                point["attempt_id"] = a.at("attempt_id");
                point["ordinal"] = a.at("ordinal");
                candidates[step][run] = std::move(point);
            }
        }
    }
    for (auto it = candidates.rbegin(); it != candidates.rend(); ++it) {
        if (it->second.size() != origin.at("jobs").size())
            continue;
        if (!patch.is_null()) {
            for (auto &source : it->second) {
                external::patched_view(source.at("view"), patch);
                source["patch"] = patch;
            }
        }
        auto source = read(parent / "study.yaml");
        auto child = compile(source, RecipeUse::study, origin.value("overrides", Json::object()));
        child["external_restore"] = {
            {"parent", origin.at("campaign_id")}, {"tick", it->first}, {"sources", it->second}};
        return create(source, child, root, binary, parent);
    }
    throw std::runtime_error("no common external checkpoint at requested tick");
}
bool report(const fs::path &root) {
    Lease lease(root);
    return reconcile(fs::absolute(root), open_lock(root), {});
}
} // namespace biosphere
