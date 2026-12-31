#pragma once
#include <cstdint>
#include <string>
#include <vector>

namespace biosphere::graph {
// Two segments per logical vertex (incoming then outgoing). Input is the
// segment offsets followed by stable edge IDs. Each segment emits two words.
struct Segments {
    std::vector<uint32_t> input, output;
    uint32_t count;
    std::string backend, device, runtime;
    uint32_t width = 0;
};
void accelerate(Segments &);
} // namespace biosphere::graph
