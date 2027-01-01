#pragma once
#include <future>
#include "core/api.hpp"

namespace biosphere {
using IndexHook = void (*)(std::string_view stage);
void index(const fs::path &path, Json &summary, IndexHook hook = nullptr,
           std::future<Json> pages = {});
Json read_segment(const fs::path &root, const Json &descriptor);
Json write_segment(const fs::path &root, const Json &rows, bool floating);
Json instruments(const fs::path &root, const Json &lock, const Json &summary, bool replay);
Json segment_evidence(const fs::path &root, const Json &lock, const Json &summary);
void export_life(const fs::path &dir, const Json &recipe, const Json &summary, std::ostream &md);
void render(const fs::path &root, const Json &lock, const Json &summary);
} // namespace biosphere
