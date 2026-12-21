#pragma once
#include "compute/api/life.hpp"
#include "core/api.hpp"
#include "io/checkpoint/publication.hpp"
#include <vector>
namespace biosphere::life {
std::string snapshot(Grid, uint64_t, std::span<const uint8_t>);
std::vector<uint8_t> decode(Grid, uint64_t, const std::string &);
Grid grid_of(const Json &model);
void preflight(const Json &lock);
void worker(const fs::path &input, const fs::path &output, Factory &create,
            checkpoint::Hook hook = nullptr);
Json storage_plan(const Json &recipe, size_t jobs);
void summarize(const fs::path &root, const Json &recipe, Json &summary);
} // namespace biosphere::life
