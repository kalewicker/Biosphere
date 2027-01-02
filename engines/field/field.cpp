#include "core/cpu_threads.hpp"
#include "core/interactive.hpp"
#include "engines/field/field.hpp"
#include "engines/field/finite.hpp"
#include "io/storage/writer.hpp"
#include <cmath>
#include <cstdlib>
#include <iostream>

namespace biosphere::field {
Grid grid_of(const Json &model) {
    auto &p = model.at("parameters");
    return {p.at("width"),
            p.at("height"),
            {p.at("diffusion_u"), p.at("diffusion_v"), p.at("feed"), p.at("kill")}};
}
namespace {
bool within_budget(uint64_t sites, uint64_t stop, uint64_t every, uint64_t period) {
    if (!stop || stop > checkpoint::max_grid_steps || !every || !period)
        return false;
    constexpr uint64_t frame_sites = 32ull << 20;
    if (stop <= 256)
        return sites * (stop + 1) <= frame_sites;
    if (sites * (stop + 1) > 16 * frame_sites)
        return false;
    // Only the union of the two schedules is written, plus the final step.
    unsigned frames = 0;
    for (uint64_t step = 0; step <= stop; ++step)
        if (step == stop || step % every == 0 || step % period == 0)
            ++frames;
    return frames <= 257 && sites * frames <= frame_sites;
}
} // namespace
void preflight(const Json &lock) {
    const auto &recipe = lock.at("recipe");
    auto &execution = recipe.at("execution");
    auto grid = grid_of(recipe.at("model"));
    auto steps = execution.at("stop").at("at").get<uint64_t>();
    const auto &record = recipe.at("record");
    auto budget = execution.at("budget_per_run").at("host_mib").get<uint64_t>() << 20;
    if (grid.size() > 1024 * 1024 || grid.size() * sizeof(Cell) * 8 > budget ||
        !within_budget(grid.size(), steps, record.at("snapshot_every"), record.at("checkpoint_every")))
        throw std::runtime_error("field host buffer or work budget exceeded");
}
int worker(const fs::path &input, const fs::path &output, Factory &create, checkpoint::Hook hook) {
    auto job = parse_json(read(input, 8 * 1024 * 1024));
    auto &model = job.at("model");
    auto grid = grid_of(model);
    uint32_t start = 0, stop = job.at("stop"), every = job.at("record").at("snapshot_every"),
             period = job.at("record").at("checkpoint_every");
    if (grid.width < 3 || grid.height < 3 || grid.size() > 1024 * 1024 || !every || !period ||
        !stop || (stop > 256 && !within_budget(grid.size(), stop, every, period)))
        throw std::runtime_error("invalid field worker request");
    std::vector<Cell> initial;
    if (job.contains("restore")) {
        auto &parent = job.at("restore");
        start = parent.at("tick");
        auto raw =
            read(input.parent_path() / "restore.field", grid.size() * sizeof(Cell) + header_size);
        if (start > stop || digest(raw) != parent.at("sha256").get<std::string>())
            throw std::runtime_error("invalid field restore");
        initial = decode(grid, start, raw);
    } else {
        initial.resize(grid.size());
        for (auto &p : model.at("initial").at("cells"))
            initial.at(p.at("y").get<size_t>() * grid.width +
                       p.at("x").get<size_t>()) = {p.at("u"), p.at("v")};
    }
    auto backend = create(grid, initial);
    unsigned threads = 0;
    if (job.contains("cpu_threads"))
        threads = configure_cpu_threads(*backend, job.at("cpu_threads"), grid.height);
    if (job.contains("device") && job.at("device") != backend->device)
        throw std::runtime_error("pinned device mismatch");
    if (backend->name != job.at("backend").get<std::string>())
        throw std::runtime_error("required field backend mismatch");
    Json centers = Json::array(), frames = Json::array(), checkpoints = Json::array(),
         hashes = Json::object();
    const auto frame = grid.size() * sizeof(Cell) + header_size;
    Interactive interactive(output, job);
    storage::Writer writer(output, frame, storage::policy());
    const auto manifest = storage::field_manifest_bytes(stop);
    // Diagnostic only. Timings stay in the worker log, outside replay evidence.
    const bool profile = std::getenv("BIOSPHERE_FIELD_TIMING") != nullptr;
    uint64_t advance = 0, validate = 0, pressure = 0, persist = 0;
    Meter::Clock::time_point before;
    for (uint32_t step = start; step <= stop; ++step) {
        if (step != start)
            backend->meter.attempted += grid.size();
        if (profile)
            before = Meter::Clock::now();
        auto cells = step == start ? std::span<const Cell>(initial) : backend->step();
        if (profile) {
            advance += Meter::since(before);
            before = Meter::Clock::now();
        }
        if (cells.size() != grid.size())
            throw std::runtime_error("incomplete field readback");
        const bool checked = step != start && backend->device_validation;
        if (checked ? backend->first_invalid != UINT32_MAX : !all_finite(cells)) {
            // Recover the first failing site in canonical row and channel order.
            auto bad = std::find_if(cells.begin(), cells.end(), [](const Cell &c) {
                return !std::isfinite(c.u) || !std::isfinite(c.v);
            });
            if (bad == cells.end())
                throw std::runtime_error("inconsistent nonfinite field classification");
            auto i = static_cast<size_t>(bad - cells.begin());
            if (checked && backend->first_invalid != 2 * i + std::isfinite(bad->u))
                throw std::runtime_error("device and host disagree on first nonfinite field value");
            std::cerr << "nonfinite field at step " << step << " x=" << i % grid.width
                      << " y=" << i / grid.width
                      << " channel=" << (!std::isfinite(bad->u) ? "u" : "v") << '\n';
            return 65;
        }
        if (profile)
            validate += Meter::since(before);
        if (step != start)
            backend->meter.commit(grid.size());
        backend->meter.observe([&] {
            auto center = cells[(grid.height / 2) * grid.width + grid.width / 2];
            centers.push_back({center.u, center.v});
        });
        bool sample = step % every == 0;
        bool save = step == start || step % period == 0 || step == stop;
        if (sample)
            frames.push_back(step);
        if (save)
            checkpoints.push_back(step);
        if (profile)
            before = Meter::Clock::now();
        bool protect = step < stop && writer.pressure(frame, frame + 4096 + manifest);
        if (profile)
            pressure += Meter::since(before);
        if (sample || save || protect) {
            if (profile)
                before = Meter::Clock::now();
            auto bytes = snapshot(grid, step, cells);
            if (save || protect) {
                writer.drain();
                hashes[std::to_string(step)] = checkpoint::commit(
                    output, job, checkpoint::Format::field, step, bytes, centers, hook, !save);
                backend->meter.committed = backend->meter.accepted;
                writer.committed(frame, 0, manifest);
                if (protect)
                    writer.finish(true, &backend->meter);
            } else {
                hashes[std::to_string(step)] = digest(bytes);
                writer.enqueue(output / (std::to_string(step) + ".field"), std::move(bytes));
            }
            if (profile)
                persist += Meter::since(before);
        }
        interactive.boundary(step, step == stop, [&] { return snapshot(grid, step, cells); });
    }
    writer.finish(false, &backend->meter);
    if (profile)
        std::cerr << "field-timing "
                  << Json{{"advance_ns", advance}, {"validate_ns", validate},
                          {"pressure_ns", pressure}, {"persist_ns", persist},
                          {"observe_ns", backend->meter.observer_ns}}
                         .dump()
                  << '\n';
    if (backend->completed != stop - start)
        throw std::runtime_error("incomplete field dispatch");
    Json trace = {{"protocol", 1},
                  {"operation", "field.gray_scott.step.v1"},
                  {"backend", backend->name},
                  {"precision", "fp32"},
                  {"start", start},
                  {"dispatches", backend->completed},
                  {"centers", centers},
                  {"frames", frames},
                  {"checkpoints", checkpoints},
                  {"sha256", hashes},
                  {"placement",
                   {{"device", backend->device},
                    {"runtime", backend->runtime},
                    {"policy", "require"},
                    {"kernel", "gray_scott"},
                    {"group_width", backend->group_width},
                    {"buffer_bytes", grid.size() * 16},
                    {"completed_steps", backend->completed},
                    {"host", "initialization, finite checks, sampling and snapshots"}}}};
    if (backend->device_validation) {
        auto &placement = trace["placement"];
        placement["buffer_bytes"] = grid.size() * 16 + sizeof(uint32_t);
        placement["host"] = "initial validation, sampling, snapshots and failure diagnostics";
        placement["validation"] = "metal.first_invalid_word.v1";
        placement["validated_steps"] = backend->completed;
    }
    if (threads)
        trace["placement"]["cpu_threads"] = threads;
    Json result = {{"protocol", 1},
                   {"run_id", job.at("run_id")},
                   {"attempt_id", job.at("attempt_id")},
                   {"value", centers.back()[1]}};
    publish(output / "evidence.json", trace.dump() + "\n");
    publish(output / "result.json", result.dump() + "\n");
    return 0;
}
void summarize(const fs::path &root, Json &summary) {
    auto traces = Json::array();
    for (auto &a : summary.at("attempts")) {
        if (!a.at("selected").get<bool>())
            continue;
        auto dir = root / a.at("path").get<std::string>();
        auto job = parse_json(read(dir / "input.json", 8 * 1024 * 1024));
        auto grid = grid_of(job.at("model"));
        auto trace = evidence(dir, a);
        if (summary.contains("placement") &&
            trace.at("placement").value("cpu_threads", Json(nullptr)) !=
                summary.at("placement").value("cpu_threads", Json(nullptr)))
            throw std::runtime_error("CPU thread receipt mismatch");
        const auto &place = trace.at("placement");
        if (summary.contains("placement") &&
            place.value("validation", Json(nullptr)) !=
                summary.at("placement").value("validation", Json(nullptr)))
            throw std::runtime_error("field validation receipt mismatch");
        if (place.contains("validation") &&
            (trace.at("backend") != "metal" || place.at("validation") != "metal.first_invalid_word.v1" ||
             place.at("validated_steps") != trace.at("dispatches") ||
             place.at("buffer_bytes") != grid.size() * 16 + sizeof(uint32_t)))
            throw std::runtime_error("inconsistent device validation");
        if (trace.at("backend") != summary.at("backend") ||
            trace.at("placement").at("completed_steps") != trace.at("dispatches") ||
            trace.at("centers").back().at(1) != a.at("value"))
            throw std::runtime_error("inconsistent field evidence");
        for (auto &[key, hash] : trace.at("sha256").items()) {
            auto bytes =
                read(dir / "output" / (key + ".field"), grid.size() * sizeof(Cell) + header_size);
            if (digest(bytes) != hash.get<std::string>())
                throw std::runtime_error("corrupt field snapshot at step " + key);
            auto step = std::stoul(key);
            auto cells = decode(grid, step, bytes);
            auto center = cells[(grid.height / 2) * grid.width + grid.width / 2];
            if (trace.at("centers").at(step - trace.at("start").get<size_t>()) !=
                Json::array({center.u, center.v}))
                throw std::runtime_error("field center differs from snapshot");
        }
        trace["run_id"] = a.at("run_id");
        traces.push_back(std::move(trace));
    }
    summary["field"] = std::move(traces);
}
} // namespace biosphere::field
