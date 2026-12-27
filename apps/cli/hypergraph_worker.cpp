#include "hypergraph_probe.hpp"
#include "io/storage/writer.hpp"
#include <iostream>
int main(int argc, char **argv) {
    using namespace biosphere::hypergraph;
#ifdef BIOSPHERE_ACCELERATOR
    auto &factory = accelerator;
#else
    auto &factory = cpu;
#endif
    try {
        if (argc == 5 && std::string_view(argv[1]) == "--preflight")
            return preflight(factory, argv[2]);
        if (argc != 3)
            return 2;
        worker(argv[1], argv[2], factory);
    } catch (const std::exception &e) {
        return biosphere::storage::failure(e);
    }
}
