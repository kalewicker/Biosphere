#include "engines/lattice/life.hpp"
#include <algorithm>
namespace biosphere::life {
namespace {
std::string header(Grid grid, uint64_t tick) {
    std::string bytes = "BSLIFE01";
    auto append = [&](uint64_t n, int count) {
        for (int i = 0; i < count; ++i) {
            bytes.push_back(static_cast<char>(n & 255));
            n >>= 8;
        }
    };
    append(grid.width, 4);
    append(grid.height, 4);
    append(static_cast<uint32_t>(grid.boundary), 4);
    append(tick, 8);
    return bytes;
}
} // namespace
std::string snapshot(Grid grid, uint64_t tick, std::span<const uint8_t> cells) {
    if (cells.size() != grid.size())
        throw std::runtime_error("invalid snapshot size");
    auto bytes = header(grid, tick);
    bytes.append(reinterpret_cast<const char *>(cells.data()), cells.size());
    return bytes;
}
std::vector<uint8_t> decode(Grid grid, uint64_t tick, const std::string &bytes) {
    const auto prefix = header(grid, tick);
    if (!bytes.starts_with(prefix) || bytes.size() - prefix.size() != grid.size())
        throw std::runtime_error("snapshot format, shape, boundary or tick mismatch");
    std::vector<uint8_t> cells(bytes.begin() + prefix.size(), bytes.end());
    if (std::any_of(cells.begin(), cells.end(), [](auto b) { return b > 1; }))
        throw std::runtime_error("nonbinary snapshot cell");
    return cells;
}
} // namespace biosphere::life
