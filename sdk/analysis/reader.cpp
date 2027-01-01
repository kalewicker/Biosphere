#include "sdk/include/biosphere_analysis.h"
#include "io/catalog/catalog.hpp"
#include <cstring>
#include <new>

namespace {
const char *copy_text(const char *value) noexcept {
    const auto length = std::strlen(value) + 1;
    auto *data = new (std::nothrow) char[length];
    if (data)
        std::memcpy(data, value, length);
    return data;
}

biosphere::Json page(const char *root, const char *descriptor) {
    using namespace biosphere;
    if (!root || !*root || !descriptor || std::strlen(descriptor) > 16384)
        throw std::runtime_error("invalid recording or descriptor");
#ifdef _WIN32
    const fs::path folder(std::u8string(reinterpret_cast<const char8_t *>(root), std::strlen(root)));
#else
    const fs::path folder(root);
#endif
    if (!fs::is_directory(fs::symlink_status(folder / "segments")))
        throw std::runtime_error("invalid recording or descriptor");
    const auto d = parse_json(descriptor);
    if (!d.at("rows").is_number_unsigned() || !d.at("offsets").is_array() ||
        d.at("offsets").size() != 9)
        throw std::runtime_error("invalid segment layout");
    for (const auto &offset : d.at("offsets"))
        if (!offset.is_number_unsigned() || offset > 128 * 1024)
            throw std::runtime_error("invalid segment offset");
    auto rows = read_segment(folder, d);
    if (!d.at("first").is_number_unsigned() ||
        !d.at("last").is_number_unsigned() || d.at("last") > 256 ||
        d.at("first") > d.at("last") ||
        d.at("last").get<unsigned>() - d.at("first").get<unsigned>() + 1 != rows.size())
        throw std::runtime_error("invalid segment range");
    unsigned step = d.at("first");
    for (const auto &row : rows) {
        if (row.at("run_id") != d.at("run_id") || row.at("attempt_id") != d.at("attempt_id") ||
            row.at("series") != d.at("series") || row.at("step") != step++ ||
            (row.at("valid") != 0 && row.at("valid") != 1) ||
            (row.at("valid") == 1) != row.at("value").is_number() ||
            (row.at("valid") == 0) != row.at("missing_reason").is_string())
            throw std::runtime_error("inconsistent observation identity or coverage");
    }
    return rows;
}
} // namespace

int biosphere_read_segment_v1(const char *root, const char *descriptor, const char **output) {
    if (!output)
        return 1;
    try {
        *output = copy_text(page(root, descriptor).dump().c_str());
        return *output ? 0 : 1;
    } catch (const std::exception &e) {
        *output = copy_text(e.what());
    } catch (...) {
        *output = nullptr;
    }
    return 1;
}

void biosphere_analysis_free_v1(const char *output) {
    delete[] output;
}
