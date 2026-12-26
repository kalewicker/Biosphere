#pragma once
#include "engines/lattice/life.hpp"
#include <iostream>
#include <stdexcept>

namespace biosphere::life {
// Replay one diagnostic arm. The caller checks the entire dense trajectory.
inline void counterfactual(const fs::path &request) {
    const auto job = parse_json(read(request));
    const auto grid = grid_of(job.at("model"));
    const auto steps = job.at("steps").get<int>();
    const auto &edits = job.at("edits");
    if (steps < 1 || steps > 256 || grid.size() > 50000u / (steps + 1) ||
        !edits.is_array() || edits.size() > 2)
        throw std::runtime_error("invalid counterfactual workload");
    const auto &input = job.at("cells");
    if (!input.is_array() || input.size() != grid.size())
        throw std::runtime_error("counterfactual grid size mismatch");
    std::vector<uint8_t> cells;
    cells.reserve(input.size());
    for (const auto &value : input) {
        if (value != 0 && value != 1)
            throw std::runtime_error("nonbinary counterfactual cell");
        cells.push_back(value.get<uint8_t>());
    }
    for (const auto &edit : edits) {
        auto &cell = cells.at(edit.at("site").get<size_t>());
        if (edit.at("old") != cell || (edit.at("new") != 0 && edit.at("new") != 1))
            throw std::runtime_error("invalid counterfactual edit");
        cell = edit.at("new").get<uint8_t>();
    }
    const auto backend = cpu(grid, cells);
    for (int tick = 0; tick <= steps; ++tick) {
        if (tick)
            backend->step();
        const auto frame = backend->cells();
        std::cout.write(reinterpret_cast<const char *>(frame.data()), frame.size());
    }
    if (!std::cout)
        throw std::runtime_error("counterfactual output failed");
}
} // namespace biosphere::life
