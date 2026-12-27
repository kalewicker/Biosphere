#pragma once
#include "core/api.hpp"

namespace biosphere {
using IndexHook = void (*)(std::string_view stage);
void index(const fs::path &path, const Json &summary, IndexHook hook = nullptr);
void export_life(const fs::path &dir, const Json &recipe, const Json &summary, std::ostream &md);
void render(const fs::path &root, const Json &lock, const Json &summary);
} // namespace biosphere
