#pragma once
#include "compute/api/life.hpp"
#include "core/api.hpp"
#include <vector>
namespace biosphere::life {
std::string snapshot(Grid, uint64_t, std::span<const uint8_t>);
std::vector<uint8_t> decode(Grid, uint64_t, const std::string &);
Grid grid_of(const Json &model);
void preflight(const Json &lock);
fs::path select_worker(const Json &lock, const fs::path &cpu_path);
void worker(const fs::path &input, const fs::path &output, Factory &create);
Json evidence(const fs::path &dir, const Json &outcome);
void summarize(const fs::path &root, Json &summary);
} // namespace biosphere::life
