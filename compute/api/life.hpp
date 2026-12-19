#pragma once
#include <cstdint>
#include <memory>
#include <span>
#include <string_view>

namespace biosphere::life {
enum class Boundary : uint32_t { fixed_zero = 0, periodic = 1 };
struct Grid {
    uint32_t width, height;
    Boundary boundary;
    uint64_t size() const { return uint64_t(width) * height; }
};
// Synchronous backend boundary. Returned bytes remain valid until the next dispatch.
struct Backend {
    virtual ~Backend() = default;
    virtual std::string_view name() const = 0;
    virtual void step() = 0;
    virtual std::span<const uint8_t> cells() const = 0;
};
std::unique_ptr<Backend> cpu(Grid grid, std::span<const uint8_t> initial);
} // namespace biosphere::life
