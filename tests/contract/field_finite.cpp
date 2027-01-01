#include "engines/field/finite.hpp"
#include <cmath>
#include <stdexcept>
#include <vector>

using namespace biosphere::field;

int main() {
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
