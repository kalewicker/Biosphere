#pragma once
#include "engines/lattice/life.hpp"
#include <chrono>

namespace biosphere::cadence {
using Clock = std::chrono::steady_clock;
inline auto elapsed(Clock::time_point start) {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start).count();
}

inline Json run(life::Factory &factory, std::string_view name, std::string_view interval,
                const fs::path &output, bool restore) {
    constexpr uint32_t stop = 4096;
    const uint32_t period = interval == "128" ? 128 : interval == "8" ? 8 : 0;
    if (!period && (interval != "0" || restore))
        throw std::runtime_error("invalid B06 cadence");
    life::Grid grid{127, 131, life::Boundary::periodic};
    std::vector<uint8_t> cells(grid.size());
    for (auto index : {1, 129, 254, 255, 256, 1459, 1460, 1586, 1587, 1715, 1716, 1842, 1843})
        cells[index] = 1;
    Json model = {
        {"parameters", {{"width", grid.width}, {"height", grid.height}, {"boundary", "periodic"}}},
        {"initial_sha256", digest(life::snapshot(grid, 0, cells))}};
    Json job = {{"model", model},
                {"run_id", "B06"},
                {"attempt_id", "retained"},
                {"stop", stop},
                {"record", {{"checkpoint_every", period}}},
                {"sample_protocol", 1}};
    if (!restore && !fs::create_directory(output))
        throw std::runtime_error("B06 needs a fresh directory");
    const uint32_t first = restore ? stop / 2 : 0;
    Json samples = Json::array();
    auto start = Clock::now();
    if (restore) {
        auto loaded = checkpoint::load(output, job, checkpoint::Format::life, first);
        cells = life::decode(grid, first, loaded.bytes);
        samples = std::move(loaded.entry.at("samples"));
    }
    auto backend = factory(grid, cells);
    auto count = backend->count();
    auto setup = elapsed(start);
    if (backend->name() != name || (restore && samples.back() != count))
        throw std::runtime_error("B06 backend or population mismatch");
    if (!restore)
        samples.push_back(count);
    std::vector<int64_t> pauses;
    if (period && !restore)
        pauses.reserve(stop / period);
    start = Clock::now();
    for (uint32_t tick = first + 1; tick <= stop; ++tick) {
        backend->step();
        samples.push_back(backend->count());
        if (!restore && period && tick % period == 0) {
            auto pause = Clock::now();
            checkpoint::commit(output, job, checkpoint::Format::life, tick,
                               life::snapshot(grid, tick, backend->cells()), samples, nullptr);
            pauses.push_back(elapsed(pause));
        }
    }
    auto duration = elapsed(start);
    auto receipt = backend->receipt();
    return {{"device", receipt.device},
            {"runtime", receipt.runtime},
            {"kernel", receipt.kernel},
            {"group_width", receipt.group_width},
            {"buffer_bytes", receipt.buffer_bytes},
            {"steps", receipt.steps},
            {"setup_ns", setup},
            {"elapsed_ns", duration},
            {"pauses_ns", pauses},
            {"samples_sha256", digest(samples.dump())},
            {"final_sha256", digest(life::snapshot(grid, stop, backend->cells()))}};
}
} // namespace biosphere::cadence
