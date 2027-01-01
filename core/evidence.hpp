#pragma once
#include <cstddef>

namespace biosphere {
// Field traces include up to 4097 pairs of FP32 center samples, 257
// snapshot digests and placement metadata. Result envelopes stay at 64 KiB.
constexpr std::size_t evidence_limit(bool field) {
    return field ? 256 * 1024 : 64 * 1024;
}
} // namespace biosphere
