#include "compute/api/neural.hpp"
#include "compute/common/neural.h"

namespace biosphere::neural {
struct Serial final : Device {
    Serial() {
        backend = "host-test";
        device = "serial";
        runtime = "C++";
        width = 1;
    }
    void execute(std::vector<float> &data, uint32_t n, uint32_t m, bool learn) override {
        for (unsigned phase = 0; phase < (learn && m ? 2u : 1u); ++phase) {
            for (unsigned k = phase ? m : n; k > 0; --k)
                neural_step(data.data(), n, m, phase, k-1);
            ++dispatches;
        }
    }
};
std::unique_ptr<Device> accelerator() { return std::make_unique<Serial>(); }
} // namespace biosphere::neural
