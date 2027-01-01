#pragma once
#include "core/api.hpp"

namespace biosphere::checkpoint {
enum class Phase {
    data_open, data_partial, data_written, data_staged, data_renamed, data_published,
    manifest_open, manifest_partial, manifest_written, manifest_staged, manifest_renamed, committed
};
using Hook = void (*)(uint32_t step, Phase phase);
enum class Format { life, field, graph };
constexpr int max_life_ticks = 4096;
constexpr uint32_t max_step(Format format) {
    return format == Format::life ? max_life_ticks : 256;
}
std::string commit(const fs::path &output, const Json &job, Format format, uint32_t step,
                   const std::string &bytes, const Json &samples, Hook hook, bool protective = false,
                   const std::vector<std::string> *births = nullptr);
void retire(const fs::path &output, uint32_t tick, bool keep_frame);
struct Generation {
    Json entry;
    std::string bytes;
};
Generation load(const fs::path &output, const Json &job, Format format, uint32_t step);
Json verified(const fs::path &output, const Json &job, Format format);
void catalog(const fs::path &root, Json &summary, Format format);
} // namespace biosphere::checkpoint
