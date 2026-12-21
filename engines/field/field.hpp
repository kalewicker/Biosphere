#pragma once
#include "compute/api/field.hpp"
#include "core/api.hpp"
#include "io/checkpoint/publication.hpp"
#include <vector>
namespace biosphere::field {
constexpr size_t header_size = 36;
Grid grid_of(const Json &model);
void preflight(const Json &lock);
std::vector<Cell> decode(Grid grid, uint32_t step, const std::string &raw);
std::string snapshot(Grid grid, uint32_t step, std::span<const Cell> cells);
int worker(const fs::path &input, const fs::path &output, Factory &create,
           checkpoint::Hook hook = nullptr);
void summarize(const fs::path &root, Json &summary);
} // namespace biosphere::field
