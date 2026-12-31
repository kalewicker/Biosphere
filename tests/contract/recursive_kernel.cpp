#include "compute/api/recursive.hpp"
#include "compute/common/recursive.h"
#include <cstring>
#include <vector>

namespace biosphere::recursive {
struct Serial final : Device {
    std::vector<unsigned> data;
    Serial() {
        backend = "host-test";
        device = "serial";
        runtime = "C++";
        width = 1;
    }
    void allocate(unsigned bytes) override { data.resize(bytes / 4); }
    void upload(unsigned offset, const void *src, unsigned bytes) override {
        std::memcpy(data.data() + offset / 4, src, bytes);
    }
    void download(unsigned offset, void *dst, unsigned bytes) override {
        std::memcpy(dst, data.data() + offset / 4, bytes);
    }
    void dispatch(unsigned nodes, unsigned count, unsigned generation) override {
        for (unsigned i = count; i > 0; --i)
            recursive_step(data.data(), nodes, count, generation, i - 1);
    }
};
std::unique_ptr<Device> accelerator() { return std::make_unique<Serial>(); }
} // namespace biosphere::recursive
