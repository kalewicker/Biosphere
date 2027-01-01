#pragma once
#include "compute/api/field.hpp"
#include <algorithm>
#include <bit>
#include <limits>

namespace biosphere::field {
// In binary32, clearing the sign orders every nonfinite encoding above
// all finite values. A single unsigned maximum lets the compiler vectorize
// both channels without fast-math or assumptions about NaN propagation.
inline bool all_finite(std::span<const Cell> cells) {
    static_assert(std::numeric_limits<float>::is_iec559 && sizeof(float) == 4);
    uint32_t largest = 0;
    for (const auto &c : cells) {
        auto u = std::bit_cast<uint32_t>(c.u) & 0x7fffffffu;
        auto v = std::bit_cast<uint32_t>(c.v) & 0x7fffffffu;
        largest = std::max(largest, std::max(u, v));
    }
    return largest < 0x7f800000u;
}
} // namespace biosphere::field
