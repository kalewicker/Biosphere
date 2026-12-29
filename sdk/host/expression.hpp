#pragma once
#include "compute/api/life.hpp"
#include "core/api.hpp"

namespace biosphere::sdk {
Json compile_expression(const std::string &source);
Json run_expression(const fs::path &artifact, const fs::path &world, std::string_view target,
                    life::Factory &factory);
} // namespace biosphere::sdk
