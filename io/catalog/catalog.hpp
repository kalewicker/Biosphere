#pragma once
#include "core/api.hpp"

namespace biosphere {
void index(const fs::path &path, const Json &summary);
void render(const fs::path &root, const Json &lock, const Json &summary);
} // namespace biosphere
