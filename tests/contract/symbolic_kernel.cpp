#include "compute/api/symbolic.hpp"
#include "compute/common/symbolic.h"

namespace biosphere::symbolic {
struct Serial final : Device {
    Serial() {
        backend = "host-test";
        device = "serial";
        runtime = "C++";
        width = 1;
    }
    void execute(std::vector<unsigned> &data, uint32_t n, uint32_t m) override {
        for (unsigned k = m; k > 0; --k)
            symbolic_step(data.data(), n, m, k-1);
        ++dispatches;
    }
};
std::unique_ptr<Device> accelerator() { return std::make_unique<Serial>(); }
} // namespace biosphere::symbolic
