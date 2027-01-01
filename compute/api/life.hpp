#pragma once
#include "compute/api/meter.hpp"
#include <cstdint>
#include <memory>
#include <span>
#include <string>
#include <string_view>

namespace biosphere::life {
#include "compute/common/local.h"
static_assert(sizeof(Program) == 1028);
enum class Boundary : uint32_t { fixed_zero = 0, periodic = 1 };
struct Grid {
    uint32_t width, height;
    Boundary boundary;
    uint32_t birth = 8, survival = 12;
    uint64_t size() const { return uint64_t(width) * height; }
};
struct Dispatch {
    std::string device, architecture, runtime, kernel;
    uint32_t group_width = 0, groups = 0, steps = 0;
    uint64_t buffer_bytes = 0;
};
// Synchronous backend boundary. Returned bytes remain valid until the next dispatch.
struct Backend {
    Meter meter;
    virtual ~Backend() = default;
    // Configure before the first step. Accelerators cannot claim CPU lanes.
    virtual unsigned configure_cpu(unsigned) { return 0; }
    virtual std::string_view name() const = 0;
    virtual Dispatch receipt() const = 0;
    virtual uint32_t count() const = 0;
    virtual void step() = 0;
    virtual void expression(const Program &program) = 0;
    // One validated owner byte per cell, followed by 512 binary outputs per rule.
    virtual void regional(std::span<const uint8_t> plan) = 0;
    virtual std::span<const uint8_t> cells() const = 0;
};
using Factory = std::unique_ptr<Backend>(Grid, std::span<const uint8_t>);
Factory accelerator;
std::unique_ptr<Backend> cpu(Grid grid, std::span<const uint8_t> initial);
// CPU-only outer-totalistic rule table used by the discovery worker.
std::unique_ptr<Backend> cpu_rule(Grid grid, std::span<const uint8_t> initial, uint16_t birth,
                                  uint16_t survival);
} // namespace biosphere::life
