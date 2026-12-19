#include "engines/field/field.hpp"
#include <bit>
#include <cmath>
#include <limits>

namespace biosphere::field {
static_assert(std::numeric_limits<float>::is_iec559 && sizeof(float) == 4);
namespace {
void append(std::string &bytes, uint32_t word) {
    for (int shift = 0; shift < 32; shift += 8)
        bytes.push_back(static_cast<char>((word >> shift) & 255));
}
std::string prefix(Grid g, uint32_t step) {
    std::string bytes = "BSGRAY01";
    append(bytes, g.width);
    append(bytes, g.height);
    append(bytes, step);
    for (auto rate : {g.rates.du, g.rates.dv, g.rates.feed, g.rates.kill})
        append(bytes, std::bit_cast<uint32_t>(rate));
    return bytes;
}
} // namespace
std::string snapshot(Grid grid, uint32_t step, std::span<const Cell> cells) {
    if (cells.size() != grid.size())
        throw std::runtime_error("invalid field size");
    auto bytes = prefix(grid, step);
    bytes.reserve(header_size + cells.size_bytes());
    for (auto c : cells) {
        append(bytes, std::bit_cast<uint32_t>(c.u));
        append(bytes, std::bit_cast<uint32_t>(c.v));
    }
    return bytes;
}
std::vector<Cell> decode(Grid grid, uint32_t step, const std::string &raw) {
    auto header = prefix(grid, step);
    if (!raw.starts_with(header) || raw.size() != header.size() + grid.size() * sizeof(Cell))
        throw std::runtime_error("field snapshot shape, rates, format or step mismatch");
    auto pos = header.size();
    auto channel = [&]() {
        uint32_t word = 0;
        for (int shift = 0; shift < 32; shift += 8)
            word |= uint32_t(static_cast<unsigned char>(raw[pos++])) << shift;
        auto value = std::bit_cast<float>(word);
        if (!std::isfinite(value))
            throw std::runtime_error("nonfinite field snapshot");
        return value;
    };
    std::vector<Cell> cells(grid.size());
    for (auto &c : cells)
        c = {channel(), channel()};
    return cells;
}
} // namespace biosphere::field
