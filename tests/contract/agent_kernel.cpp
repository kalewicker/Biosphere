// Exercise the device arithmetic on headless builders without advertising a GPU.
#include "compute/api/agent.hpp"
#include "compute/common/agent.h"

namespace biosphere::agent {
void accelerate(Batch &batch) {
    batch.backend = "host-test";
    batch.device = "serial";
    batch.runtime = "C++";
    batch.width = 1;
    unsigned n = batch.data.size() / 16;
    for (unsigned phase = 0; phase < 2; ++phase)
        for (unsigned i = n; i > 0; --i)
            agent_step(batch.data.data(), n, phase, i - 1);
}
} // namespace biosphere::agent
