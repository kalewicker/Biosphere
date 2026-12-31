// Exercise the device arithmetic on headless builders without advertising a GPU.
#include "compute/api/vm.hpp"
#include "compute/common/vm.h"

namespace biosphere::vm {
void accelerate(Batch &batch) {
    batch.backend = "host-test";
    batch.device = "serial";
    batch.runtime = "C++";
    batch.width = 1;
    unsigned n = batch.count;
    for (unsigned i = n; i > 0; --i)
        vm_step(batch.data.data(), n, i - 1);
}
} // namespace biosphere::vm
