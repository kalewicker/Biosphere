// Exercise the device arithmetic on headless builders without advertising a GPU.
#include "compute/api/token.hpp"
#include "compute/common/token.h"

namespace biosphere::token {
void accelerate(Batch &batch) {
    batch.backend = "host-test";
    batch.device = "serial";
    batch.runtime = "C++";
    batch.width = 1;
    unsigned n = batch.data[0];
    for (unsigned phase = 0; phase < 2; ++phase)
        for (unsigned i = n; i > 0; --i)
            token_step(batch.data.data(), n, phase, i - 1);
}
} // namespace biosphere::token
