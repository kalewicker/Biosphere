#include "graph.hpp"
#include <iostream>

int main(int argc, char **argv) {
    using namespace biosphere;
    try {
        if (argc != 2)
            throw std::invalid_argument("expected a graph request");
        auto request = parse_json(read(argv[1], 32 * 1024 * 1024));
        auto result = graph::reduce(request, graph::accelerate);
        std::cout << result.dump() << '\n';
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "biosphere: " << e.what() << '\n';
        return 2;
    }
}
