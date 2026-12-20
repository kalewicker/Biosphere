#pragma once
#include "core/api.hpp"
namespace biosphere::sdk {
int command(int argc, char **argv, const fs::path &bin);
Json migrate(const fs::path &source, const fs::path &target);
Json inspect(const fs::path &path);
} // namespace biosphere::sdk
