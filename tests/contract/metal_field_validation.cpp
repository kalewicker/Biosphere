#include "compute/api/field.hpp"
#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <vector>

using namespace biosphere::field;

int main() {
    // Partial final group and simultaneous failures in different groups.
    Grid grid{19, 13};
    std::vector<Cell> cells(grid.size());
    auto device = checked_metal(grid, cells);
    if (!device->device_validation || device->meter.device_peak_bytes != grid.size() * 16 + 4)
        throw std::runtime_error("missing device validation buffer");
    auto check = [&](uint32_t expected) {
        device->replace(cells);
        auto result = device->step();
        uint32_t first = UINT32_MAX;
        for (size_t i = 0; i < result.size(); ++i) {
            if (!std::isfinite(result[i].u) || !std::isfinite(result[i].v)) {
                first = static_cast<uint32_t>(2 * i + std::isfinite(result[i].u));
                break;
            }
        }
        if (first != expected || device->first_invalid != first)
            throw std::runtime_error("invalid Metal first-failure rank");
    };
    check(UINT32_MAX);
    // U=0 keeps the reaction finite while the V stencil overflows.
    cells.back() = {0, std::numeric_limits<float>::max()};
    check(2 * cells.size() - 1);
    cells[109] = {1, 1e20f};
    cells[7] = {1, 1e20f};
    check(14);
    std::fill(cells.begin(), cells.end(), Cell{});
    check(UINT32_MAX);
    if (device->completed != 4 || device->meter.commands != 4)
        throw std::runtime_error("validation requires a single dispatch per step");
}
