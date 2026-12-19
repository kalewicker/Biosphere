#include "engines/lattice/life.hpp"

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
} // namespace
void preflight(const Json &lock) {
    const auto &recipe = lock.at("recipe");
    const auto &execution = recipe.at("execution");
    const auto &record = recipe.at("record");
    const auto &endpoints = recipe.at("analysis").at("endpoints");
    auto size = grid_of(recipe.at("model")).size();
    int stop = execution.at("stop").at("at");
    uint64_t budget = execution.at("budget_per_run").at("host_mib").get<uint64_t>() << 20;
    if (lock.at("jobs").size() > 64 || size > budget / 5 || size > 16 * 1024 * 1024 || stop > 256 ||
        size * (stop + 1) * lock.at("jobs").size() > 128 * 1024 * 1024)
        throw std::runtime_error("Life reference grid, tick or campaign work budget exceeded");
    if (record.at("observations").size() != 2 || cadence(record, "sum_u32") != 1 ||
        cadence(record, "snapshot") < 1 || endpoints.size() != 1 || endpoints[0].at("at") != stop)
        throw std::runtime_error(
            "Life requires per-tick counts, grid snapshots and a final count endpoint");
    for (auto &obs : record.at("observations"))
        if (obs.at("reducer") == "sum_u32" && endpoints[0].at("series") != obs.at("id"))
            throw std::runtime_error("Life endpoint must use sum_u32");
}
void worker(const fs::path &input, const fs::path &output, Factory &create) {
    auto job = parse_json(read(input, 8 * 1024 * 1024));
    const auto &model = job.at("model");
    const auto grid = grid_of(model);
    const auto &record = job.at("record");
    int every = cadence(record, "snapshot"), period = record.at("checkpoint_every");
    int start = 0, stop = job.at("stop");
    if (grid.size() > 16 * 1024 * 1024 || period <= 0 || every <= 0 || stop > 256 || stop < 1)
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
    auto backend = create(grid, initial);
    if (backend->name() != job.value("backend", "cpu"))
        throw std::runtime_error("required backend mismatch");
    Json counts = Json::array(), frames = Json::array(), checkpoints = Json::array(),
         hashes = Json::object();
    for (int tick = start; tick <= stop; ++tick) {
        if (tick != start)
            backend->step();
        counts.push_back(backend->count());
        bool observe = tick % every == 0;
        bool save = tick == start || tick % period == 0 || tick == stop;
        if (observe)
            frames.push_back(tick);
        if (save)
            checkpoints.push_back(tick);
        if (observe || save) {
            auto bytes = snapshot(grid, tick, backend->cells());
            publish(output / filename(tick), bytes);
            hashes[std::to_string(tick)] = digest(bytes);
        }
    }
    Json trace = {
        {"protocol", 1},    {"backend", backend->name()}, {"operation", "lattice.life.step.v1"},
        {"start", start},   {"dispatches", stop - start}, {"counts", counts},
        {"frames", frames}, {"checkpoints", checkpoints}, {"sha256", hashes}};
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
    Json result = {{"protocol", 1},
                   {"run_id", job.at("run_id")},
                   {"attempt_id", job.at("attempt_id")},
                   {"value", counts.back()}};
    publish(output / "evidence.json", trace.dump() + "\n");
    publish(output / "result.json", result.dump() + "\n");
}
Json evidence(const fs::path &dir, const Json &outcome) {
    auto raw = read(dir / "output/evidence.json", 65536);
    if (digest(raw) != outcome.at("evidence_sha256").get<std::string>())
        throw std::runtime_error("Life evidence digest mismatch");
    return parse_json(raw);
}
void summarize(const fs::path &root, Json &summary) {
    auto traces = Json::array();
    for (auto &a : summary.at("attempts")) {
        if (!a.at("selected").get<bool>())
            continue;
        auto dir = root / a.at("path").get<std::string>();
        auto trace = evidence(dir, a);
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
    summary["life"] = traces;
    if (traces.size() != 2 || summary.at("planned") != 2)
        return;
    const auto &a = traces[0];
    const auto &b = traces[1];
    Json compare = {{"first_count_difference", nullptr}, {"first_frame_difference", nullptr}};
    for (size_t i = 0; i < a.at("counts").size(); ++i)
        if (a.at("counts")[i] != b.at("counts").at(i)) {
            compare["first_count_difference"] = a.at("start").get<int>() + i;
            break;
        }
    for (auto &tick : a.at("frames")) {
        auto path = [&](size_t i) {
            return root / summary.at("runs")[i].at("source").get<std::string>() / "output" /
                   filename(tick);
        };
        // Boundaries differ even when all cells agree. Compare only the payload.
        auto left = read(path(0), 16 * 1024 * 1024 + 28),
             right = read(path(1), 16 * 1024 * 1024 + 28);
        if (left.compare(28, std::string::npos, right, 28, std::string::npos) != 0) {
            compare["first_frame_difference"] = tick;
            break;
        }
    }
    summary["comparison"] = compare;
}
} // namespace biosphere::life
