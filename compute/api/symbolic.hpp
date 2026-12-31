#pragma once
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

namespace biosphere::symbolic {
struct Device {
    std::string backend, device, runtime;
    uint32_t width = 0, dispatches = 0;
    virtual ~Device() = default;
    virtual void execute(std::vector<unsigned> &, uint32_t, uint32_t) = 0;
};
std::unique_ptr<Device> accelerator();
} // namespace biosphere::symbolic
