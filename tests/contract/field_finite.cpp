#include "engines/field/finite.hpp"
#include <bit>
#include <cmath>
#include <stdexcept>
#include <vector>

using namespace biosphere::field;

int main() {
    // Shift the start by one cell to exercise non-vector-aligned spans.
    // Poison both guards so a rounded-up scan will reject a finite span.
    std::vector<Cell> guarded(131);
    guarded.front().v = std::numeric_limits<float>::infinity();
    guarded.back().u = std::numeric_limits<float>::quiet_NaN();
    for (size_t n = 0; n <= 129; ++n) {
        auto view = std::span(guarded).subspan(1, n);
        guarded[n + 1].u = std::numeric_limits<float>::infinity();
        if (!all_finite(view))
            throw std::runtime_error("finite scan crossed span boundary");
        if (n) {
            view.back().v = -std::numeric_limits<float>::infinity();
            if (all_finite(view))
                throw std::runtime_error("last channel skipped");
            view.back().v = 0;
        }
        guarded[n + 1].u = 1;
    }
    std::vector<Cell> cells(129);
    for (size_t n = 0; n <= cells.size(); ++n) {
        auto view = std::span(cells).first(n);
        if (!all_finite(view))
            throw std::runtime_error("finite field rejected");
        for (auto &c : view) {
            for (float *channel : {&c.u, &c.v}) {
                for (uint32_t bits : {0u, 1u, 0x007fffffu, 0x00800000u, 0x7f7fffffu,
                                      0x7f800000u, 0x7f800001u, 0x7fc00000u, 0x7fffffffu}) {
                    for (uint32_t sign : {0u, 0x80000000u}) {
                        *channel = std::bit_cast<float>(bits | sign);
                        if (all_finite(view) != std::isfinite(*channel))
                            throw std::runtime_error("field classification mismatch");
                    }
                }
                *channel = 0;
            }
        }
    }
}
