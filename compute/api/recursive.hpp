#pragma once
#include <cstdint>
#include <memory>
#include <string>

namespace biosphere::recursive {
struct Device {
    std::string backend, device, runtime;
    unsigned width = 0;
    virtual ~Device() = default;
    virtual void allocate(unsigned bytes) = 0;
    virtual void upload(unsigned offset, const void *src, unsigned bytes) = 0;
    virtual void download(unsigned offset, void *dst, unsigned bytes) = 0;
    virtual void dispatch(unsigned nodes, unsigned count, unsigned generation) = 0;
};
std::unique_ptr<Device> accelerator();
} // namespace biosphere::recursive
