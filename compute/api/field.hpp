#pragma once
#include "compute/api/meter.hpp"
#include <cstdint>
#include <memory>
#include <span>
#include <string>
namespace biosphere::field {
struct Cell {
    float u = 1, v = 0;
};
static_assert(sizeof(Cell) == 8);
struct Rates {
    float du = 0.16f, dv = 0.08f, feed = 0.035f, kill = 0.065f;
};
static_assert(sizeof(Rates) == 16);
struct Grid {
    uint32_t width, height;
    Rates rates{};
    uint64_t size() const { return uint64_t(width) * height; }
};
struct Backend {
    Meter meter;
    std::string name, device, runtime;
    uint32_t group_width = 1, completed = 0;
    // Checked kernels publish the first invalid interleaved FP32 word
    // after each synchronous step. Initial and restored cells are host checked.
    bool device_validation = false;
    uint32_t first_invalid = UINT32_MAX;
    virtual ~Backend() = default;
    // Configure before the first step. Accelerators cannot claim CPU lanes.
    virtual unsigned configure_cpu(unsigned) { return 0; }
    // Install a settled exchange at an existing tick. Invalidates the last step span.
    virtual void replace(std::span<const Cell> cells) = 0;
    virtual std::span<const Cell> step() = 0;
};
using Factory = std::unique_ptr<Backend>(Grid, std::span<const Cell>);
Factory cpu, accelerator, checked_metal;
} // namespace biosphere::field
