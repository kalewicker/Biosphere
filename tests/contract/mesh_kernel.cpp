#include "compute/api/mesh.hpp"
#include "compute/common/mesh.h"

namespace biosphere::mesh {
struct Serial final : Device {
    Serial() {
        backend = "host-test";
        device = "serial";
        runtime = "C++";
        width = 1;
    }
    void execute(std::vector<float> &data, uint32_t n, uint32_t m) override {
        for (unsigned phase = 0; phase < 2u; ++phase) {
            for (unsigned k = phase ? n : m; k > 0; --k)
                mesh_step(data.data(), n, m, phase, k-1);
            ++dispatches;
        }
    }
};
std::unique_ptr<Device> accelerator() { return std::make_unique<Serial>(); }
} // namespace biosphere::mesh
