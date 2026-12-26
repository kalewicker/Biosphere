#pragma once
#ifdef BIOSPHERE_TRACE
#include <bit>
#include <cstddef>
#include <cstdint>
#include <iostream>

namespace biosphere::trace {
// Only the diagnostic binary can remove a match before arbitration.
struct Intervention {
    uint32_t dispatch = 0, left = 0, right = 0;
    bool apply = false, found = false;
};
inline Intervention intervention;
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
