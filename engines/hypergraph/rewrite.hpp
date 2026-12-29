#pragma once
#include "core/api.hpp"

namespace biosphere::hypergraph {
Json compile_rewrites(const std::string &source);
Json execute_rewrites(const Json &program, const fs::path &world, const fs::path &previous);
} // namespace biosphere::hypergraph
