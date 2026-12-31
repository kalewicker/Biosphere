#pragma once
#include <cstdint>
#include <string>
#include <vector>

namespace biosphere::vm {
struct Batch {
    std::vector<uint32_t> data;
    std::string backend, device, runtime;
    uint32_t width = 0, count = 0;
};
void accelerate(Batch &);
} // namespace biosphere::vm
