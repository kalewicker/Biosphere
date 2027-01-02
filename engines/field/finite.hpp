#pragma once
#include "compute/api/field.hpp"
#include <algorithm>
#include <cstring>
#include <limits>

namespace biosphere::field {
// In binary32, clearing the sign orders every nonfinite encoding above
// all finite values. A single unsigned maximum lets the compiler vectorize
// both channels without fast-math or assumptions about NaN propagation.
inline bool all_finite(std::span<const Cell> cells) {
    static_assert(std::numeric_limits<float>::is_iec559 && sizeof(float) == 4);
    static_assert(sizeof(Cell) == 2 * sizeof(uint32_t));
    // Both channels use the same predicate. Scan consecutive words so
    // vector loads need no deinterleaving. memcpy avoids type punning.
    auto bytes = std::as_bytes(cells);
    uint32_t largest = 0;
    for (size_t i = 0; i < bytes.size(); i += sizeof(uint32_t)) {
        uint32_t word;
        std::memcpy(&word, bytes.data() + i, sizeof(word));
        largest = std::max(largest, word & 0x7fffffffu);
    }
    return largest < 0x7f800000u;
}
} // namespace biosphere::field
