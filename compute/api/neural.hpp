#pragma once
#include "engines/neural/sparse.hpp"
#include <memory>

namespace biosphere::neural {
struct Device : Provider {
    std::string backend, device, runtime;
    uint32_t width = 0, dispatches = 0, fan_in = 0;
    size_t peak = 0, ring = 0;
    std::string profile() const final { return "neural.sparse32." + backend + ".v1"; }
    void step(Network &, std::span<const double>, std::span<const double>) final;
    virtual void execute(std::vector<float> &, uint32_t, uint32_t, bool) = 0;
};
std::unique_ptr<Device> accelerator();
} // namespace biosphere::neural
