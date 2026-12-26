#pragma once
#ifdef BIOSPHERE_TRACE
#include <bit>
#include <cstddef>
#include <cstdint>
#include <iostream>

namespace biosphere::trace {
// One serial worker per process. A line ends at each write or arbitration decision.
template <class... T> void record(const char *op, T... values) {
    std::cout << op;
    ((std::cout << ' ' << values), ...);
    std::cout << '\n';
}
template <class T> struct Reads {
    const T *data;
    const T &operator[](std::size_t index) const {
        std::cout << index << ' ';
        return data[index];
    }
};
inline auto bits(float x) { return std::bit_cast<std::uint32_t>(x); }
} // namespace biosphere::trace
#endif
