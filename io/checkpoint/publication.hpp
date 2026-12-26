#pragma once
#include "core/api.hpp"

namespace biosphere::checkpoint {
enum class Phase { data_staged, data_published, manifest_staged, committed };
using Hook = void (*)(uint32_t step, Phase phase);
enum class Format { life, field, graph };
std::string commit(const fs::path &output, const Json &job, Format format, uint32_t step,
                   const std::string &bytes, Hook hook, bool protective = false,
                   const std::vector<std::string> *births = nullptr);
void retire(const fs::path &output, uint32_t tick, bool keep_frame);
Json verified(const fs::path &output, const Json &job, Format format);
void catalog(const fs::path &root, Json &summary, Format format);
} // namespace biosphere::checkpoint
