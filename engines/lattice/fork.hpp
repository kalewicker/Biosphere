#pragma once
#include "engines/lattice/life.hpp"

namespace biosphere::life {
void validate_plan(const Json &plan, Grid grid, int stop);
void verify_region(const Json &plan, Grid grid, std::vector<uint8_t> &cells);
Json fork_lock(const Json &source);
Json apply_branch(const Json &job, Grid grid, std::vector<uint8_t> &cells);
std::string trajectory_digest(const Json &trace);
void compare_branches(const fs::path &root, Json &summary);
} // namespace biosphere::life
