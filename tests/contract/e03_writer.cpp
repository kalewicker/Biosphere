// Test executable only. The production worker has no fault-injection switch.
#include "engines/hypergraph/hypergraph.hpp"
#include <csignal>
#include <cstdlib>
#include <string_view>

int main(int argc, char **argv) {
    if (argc == 5 && std::string_view(argv[1]) == "--preflight")
        return std::string_view(argv[2]) == "cpu" ? 0 : 2;
    if (argc != 3 || !std::getenv("E03_PHASE"))
        return 2;
    using namespace biosphere::hypergraph;
    worker(argv[1], argv[2], cpu, [](uint32_t batch, bool published) {
        std::string_view phase = std::getenv("E03_PHASE");
        if (batch == 5 && phase == (published ? "after" : "before"))
            std::raise(SIGKILL);
    });
    return 3; // Missing the target must never look like success.
}
