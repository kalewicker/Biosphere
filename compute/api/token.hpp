#pragma once
#include <cstdint>
#include <string>
#include <vector>

namespace biosphere::token {
struct Batch {
    std::vector<uint32_t> data;
    std::string backend, device, runtime;
    uint32_t width = 0;
};
void accelerate(Batch &);
} // namespace biosphere::token
