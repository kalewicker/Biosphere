#pragma once
#include "engines/particle/system.hpp"
#include <memory>
#include <string>

namespace biosphere::particle {
struct Device : ForceProvider {
    std::string backend, device, runtime;
    uint32_t width = 0, dispatches = 0;
    size_t peak = 0;
    void solve(const std::vector<Contact> &, std::vector<Vec> &) final;
    virtual void execute(std::vector<float> &, uint32_t, uint32_t) = 0;
};
std::unique_ptr<Device> accelerator();
} // namespace biosphere::particle
