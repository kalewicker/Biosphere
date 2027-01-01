#include "hypergraph_probe.hpp"
#include "io/storage/writer.hpp"
#include "rewrite_benchmark.hpp"
#include <iostream>
int main(int argc, char **argv) {
    using namespace biosphere::hypergraph;
#ifdef BIOSPHERE_ACCELERATOR
    auto &factory = accelerator;
#else
    auto &factory = cpu;
#endif
    try {
        if ((argc == 5 || argc == 6) && std::string_view(argv[1]) == "--benchmark") {
            std::cout << benchmark(factory, argv[2], argv[3], argv[4], argv[5]).dump() << '\n';
            return 0;
        }
        if ((argc == 5 || argc == 6) && std::string_view(argv[1]) == "--preflight")
            return preflight(factory, argv[2], argv[5]);
        if (argc != 3)
            return 2;
        worker(argv[1], argv[2], factory);
    } catch (const std::exception &e) {
        return biosphere::storage::failure(e);
    }
}
