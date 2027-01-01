#include "core/grid_threads.hpp"
#include "core/interactive.hpp"
#include "engines/lattice/life.hpp"
#include "engines/lattice/fork.hpp"
#include "io/storage/writer.hpp"
#include <algorithm>
#include <map>
#include <set>

namespace biosphere::life {
Grid grid_of(const Json &model) {
    const auto &p = model.at("parameters");
    return {p.at("width"), p.at("height"),
            p.at("boundary") == "periodic" ? Boundary::periodic : Boundary::fixed_zero};
}
namespace {
int cadence(const Json &record, const std::string &reducer) {
    for (const auto &obs : record.at("observations"))
        if (obs.at("reducer") == reducer)
            return obs.at("every");
    throw std::runtime_error("Life requires one sum_u32 and one snapshot observation");
}
std::string filename(int tick) { return std::to_string(tick) + ".life"; }
bool within_work_budget(uint64_t cells, int stop, size_t jobs, const Json &record) {
    if (stop < 1 || stop > checkpoint::max_grid_steps || jobs * (stop + 1) > 64 * 257)
        return false;
    constexpr uint64_t short_limit = 128ull << 20;
    const auto work = cells * (stop + 1) * jobs;
    if (stop <= 256)
        return work <= short_limit;
    // Long campaigns trade snapshot frequency for more compute. Count all
    // writes, including rolling checkpoints that are subsequently retired.
    if (work > 16 * short_limit)
        return false;
    int every = cadence(record, "snapshot"), period = record.at("checkpoint_every");
    if (every < 1 || period < 1)
        return false;
    unsigned frames = 0;
    for (int tick = 0; tick <= stop; ++tick)
        if (tick == stop || tick % every == 0 || tick % period == 0)
            ++frames;
    return frames <= 257 && cells * frames * jobs <= short_limit;
}
struct Schedule {
    int start, stop, every, period;
    bool initial, pinned;
    std::set<int> pins;
    Schedule(const Json &record, int first, int last)
        : start(first), stop(last), every(cadence(record, "snapshot")),
          period(record.at("checkpoint_every")) {
        const auto &keep = record.at("keep");
        initial = std::find(keep.begin(), keep.end(), "initial") != keep.end();
        if (record.contains("pinned_ticks"))
            pins = record.at("pinned_ticks").get<std::set<int>>();
        pinned = std::find(keep.begin(), keep.end(), "pinned") != keep.end();
    }
    bool observe(int t) const { return t % every == 0; }
    bool checkpoint(int t) const { return t == start || t == stop || t % period == 0; }
    bool retain(int t) const {
        return t == stop || (initial && t == start) ||
               (pinned && checkpoint(t) && (observe(t) || pins.contains(t)));
    }
};
} // namespace

Json storage_plan(const Json &recipe, size_t jobs) {
    Schedule schedule(recipe.at("record"), 0, recipe.at("execution").at("stop").at("at"));
    auto bytes = grid_of(recipe.at("model")).size() + 28;
    uint64_t files = 0;
    auto retained = Json::array();
    for (int t = 0; t <= schedule.stop; ++t) {
        if (schedule.retain(t))
            retained.push_back(t);
        if (schedule.observe(t) || schedule.retain(t))
            ++files;
    }
    return {{"retained_checkpoints", retained},
            {"snapshot_bytes", files * bytes * jobs},
            {"snapshot_bytes_upper_bound", (files * jobs + 2) * bytes}};
}

void preflight(const Json &lock) {
    const auto &recipe = lock.at("recipe");
    const auto &execution = recipe.at("execution");
    const auto &record = recipe.at("record");
    const auto &endpoints = recipe.at("analysis").at("endpoints");
    auto size = grid_of(recipe.at("model")).size();
    int stop = execution.at("stop").at("at");
    uint64_t budget = execution.at("budget_per_run").at("host_mib").get<uint64_t>() << 20;
    const auto jobs = lock.at("jobs").size();
    if (jobs > 1000 || size > budget / 7 || size > 16 * 1024 * 1024 ||
        !within_work_budget(size, stop, jobs, record))
        throw std::runtime_error("Life reference grid, tick or campaign work budget exceeded");
    if (record.at("observations").size() != 2 || cadence(record, "sum_u32") != 1 ||
        cadence(record, "snapshot") < 1 || endpoints.size() != 1 || endpoints[0].at("at") != stop)
        throw std::runtime_error(
            "Life requires per-tick counts, grid snapshots and a final count endpoint");
    for (auto &obs : record.at("observations"))
        if (obs.at("reducer") == "sum_u32" && endpoints[0].at("series") != obs.at("id"))
            throw std::runtime_error("Life endpoint must use sum_u32");
}
void worker(const fs::path &input, const fs::path &output, Factory &create, checkpoint::Hook hook) {
    auto job = parse_json(read(input, 8 * 1024 * 1024));
    const auto &model = job.at("model");
    const auto grid = grid_of(model);
    const auto &record = job.at("record");
    int start = 0, stop = job.at("stop");
    if (grid.size() > 16 * 1024 * 1024 || record.at("checkpoint_every").get<int>() <= 0 ||
        cadence(record, "snapshot") <= 0 || stop < 1 ||
        (stop > 256 && !within_work_budget(grid.size(), stop, 1, record)))
        throw std::runtime_error("invalid Life worker request");
    std::vector<uint8_t> initial;
    if (job.contains("restore")) {
        const auto &restore = job.at("restore");
        start = restore.at("tick");
        auto raw = read(input.parent_path() / "restore.life", grid.size() + 28);
        if (start < 0 || start > stop || restore.at("sha256").get<std::string>() != digest(raw))
            throw std::runtime_error("invalid restore input");
        initial = decode(grid, start, raw);
    } else {
        initial.resize(grid.size());
        for (const auto &xy : model.at("initial").at("cells"))
            initial.at(xy[1].get<size_t>() * grid.width + xy[0].get<size_t>()) = 1;
    }
    Json journal;
    if (job.contains("branch")) {
        journal = apply_branch(job, grid, initial);
        publish(output / "journal.json", journal.dump() + "\n");
    }
    auto backend = create(grid, initial);
    unsigned threads = 0;
    if (job.contains("cpu_threads"))
        threads = configure_grid_threads(*backend, job.at("cpu_threads"), grid.height);
    std::vector<uint8_t>().swap(initial); // Free staging before checkpoint readback.
    if (job.contains("device") && job.at("device") != backend->receipt().device)
        throw std::runtime_error("pinned device mismatch");
    if (backend->name() != job.value("backend", "cpu"))
        throw std::runtime_error("required backend mismatch");
    Json counts = Json::array(), frames = Json::array(), checkpoints = Json::array(),
         hashes = Json::object();
    Schedule schedule(record, start, stop);
    const auto frame = grid.size() + 28;
    Interactive interactive(output, job);
    storage::Writer writer(output, frame, storage::policy());
    const auto manifest = storage::life_manifest_bytes(stop);
    int rolling = -1;
    for (int tick = start; tick <= stop; ++tick) {
        if (tick != start) {
            backend->meter.attempted += grid.size();
            backend->step();
            backend->meter.commit(grid.size());
        }
        backend->meter.observe([&] { counts.push_back(backend->count()); });
        bool observe = schedule.observe(tick), save = schedule.checkpoint(tick);
        bool protect = tick < stop && writer.pressure(frame, frame + 4096 + manifest);
        if (observe)
            frames.push_back(tick);
        auto boundary = [&] {
            interactive.boundary(tick, tick == stop,
                                 [&] { return snapshot(grid, tick, backend->cells()); });
        };
        if (!observe && !save && !protect) {
            boundary();
            continue;
        }
        auto bytes = snapshot(grid, tick, backend->cells());
        std::string hash;
        if (save || protect) {
            writer.drain();
            hash =
                checkpoint::commit(output, job, checkpoint::Format::life, tick, bytes, counts, hook, !save);
            backend->meter.committed = backend->meter.accepted;
            writer.committed(frame, rolling < 0 ? 0 : manifest + (schedule.observe(rolling) ? 0 : frame),
                             manifest);
            if (protect)
                writer.finish(true, &backend->meter);
            if (rolling >= 0)
                checkpoint::retire(output, rolling, schedule.observe(rolling));
            rolling = schedule.retain(tick) ? -1 : tick;
            if (schedule.retain(tick))
                checkpoints.push_back(tick);
        } else {
            hash = digest(bytes);
            writer.enqueue(output / filename(tick), std::move(bytes));
        }
        if (observe || schedule.retain(tick))
            hashes[std::to_string(tick)] = hash;
        boundary();
    }
    writer.finish(false, &backend->meter);
    Json trace = {
        {"protocol", 1},    {"backend", backend->name()}, {"operation", "lattice.life.step.v1"},
        {"start", start},   {"dispatches", stop - start}, {"counts", counts},
        {"frames", frames}, {"checkpoints", checkpoints}, {"sha256", hashes}};
    if (!journal.is_null())
        trace["journal"] = journal;
    const auto receipt = backend->receipt();
    if (receipt.steps != static_cast<uint32_t>(stop - start))
        throw std::runtime_error("incomplete Life dispatch");
    trace["placement"] = {{"policy", "require"},
                          {"device", receipt.device},
                          {"architecture", receipt.architecture},
                          {"runtime", receipt.runtime},
                          {"kernel", receipt.kernel},
                          {"group_width", receipt.group_width},
                          {"groups", receipt.groups},
                          {"buffer_bytes", receipt.buffer_bytes},
                          {"completed_steps", receipt.steps},
                          {"count_samples", counts.size()},
                          {"count_backend", backend->name()}};
    if (threads)
        trace["placement"]["cpu_threads"] = threads;
    Json result = {{"protocol", 1},
                   {"run_id", job.at("run_id")},
                   {"attempt_id", job.at("attempt_id")},
                   {"value", counts.back()}};
    publish(output / "evidence.json", trace.dump() + "\n");
    publish(output / "result.json", result.dump() + "\n");
}
void summarize(const fs::path &root, const Json &recipe, Json &summary) {
    auto traces = Json::array();
    for (auto &a : summary.at("attempts")) {
        if (!a.at("selected").get<bool>())
            continue;
        auto dir = root / a.at("path").get<std::string>();
        auto trace = evidence(dir, a);
        if (summary.contains("placement") &&
            trace.at("placement").value("cpu_threads", Json(nullptr)) !=
                summary.at("placement").value("cpu_threads", Json(nullptr)))
            throw std::runtime_error("CPU thread receipt mismatch");
        if (trace.at("backend") != summary.at("backend") ||
            (trace.at("backend") != "cpu" &&
             trace.at("placement").at("completed_steps") != trace.at("dispatches")))
            throw std::runtime_error("invalid placement evidence");
        for (auto &[key, hash] : trace.at("sha256").items()) {
            auto bytes = read(dir / "output" / filename(std::stoi(key)), 16 * 1024 * 1024 + 28);
            if (digest(bytes) != hash.get<std::string>())
                throw std::runtime_error("corrupt Life snapshot at tick " + key);
        }
        trace["run_id"] = a.at("run_id");
        traces.push_back(trace);
    }
    summary["life"] = std::move(traces);
    if (summary.contains("fork"))
        return;
    const auto &pair = recipe.at("analysis").at("compare");
    if (pair.size() != 2 || pair[0] == pair[1]) {
        // Old v1 locks may predate contrast validation. Keep their raw evidence readable.
        summary["comparison_error"] = "expected two distinct treatments";
        return;
    }
    std::map<std::pair<std::string, int>, const Json *> runs;
    std::map<std::string, const Json *> selected;
    for (const auto &run : summary.at("runs"))
        runs.emplace(
            std::make_pair(run.at("treatment").get<std::string>(), run.at("seed").get<int>()),
            &run);
    for (const auto &trace : summary.at("life"))
        selected.emplace(trace.at("run_id").get<std::string>(), &trace);

    auto rows = Json::array();
    for (const auto &seed : recipe.at("replication").at("seeds")) {
        auto member = [&](const Json &id) -> const Json & {
            return *runs.at({id.get<std::string>(), seed.get<int>()});
        };
        const auto &left = member(pair[0]), &right = member(pair[1]);
        Json row = {{"seed", seed},
                    {"treatments", pair},
                    {"run_ids", {left.at("run_id"), right.at("run_id")}},
                    {"states", {left.at("state"), right.at("state")}},
                    {"status", "missing"},
                    {"first_count_difference", nullptr},
                    {"first_frame_difference", nullptr}};
        if (left.at("state") == "completed" && right.at("state") == "completed") {
            const auto &a = *selected.at(left.at("run_id").get<std::string>());
            const auto &b = *selected.at(right.at("run_id").get<std::string>());
            if (a.at("start") != b.at("start") || a.at("frames") != b.at("frames") ||
                a.at("counts").size() != b.at("counts").size())
                throw std::runtime_error("unaligned Life comparison");
            row["status"] = "complete";
            for (size_t i = 0; i < a.at("counts").size(); ++i)
                if (a.at("counts")[i] != b.at("counts")[i]) {
                    row["first_count_difference"] = a.at("start").get<int>() + i;
                    break;
                }
            for (const auto &tick : a.at("frames")) {
                auto frame = [&](const Json &run) {
                    return read(root / run.at("source").get<std::string>() / "output" /
                                    filename(tick),
                                16 * 1024 * 1024 + 28);
                };
                // Compare cells only. Boundary metadata differs even on identical grids.
                if (frame(left).compare(28, std::string::npos, frame(right), 28,
                                        std::string::npos) != 0) {
                    row["first_frame_difference"] = tick;
                    break;
                }
            }
            // Preserve the two-job viewer and v1 report interface.
            if (summary.at("planned") == 2)
                summary["comparison"] = {{"first_count_difference", row["first_count_difference"]},
                                         {"first_frame_difference", row["first_frame_difference"]}};
        }
        rows.push_back(std::move(row));
    }
    summary["comparisons"] = std::move(rows);
}
} // namespace biosphere::life
