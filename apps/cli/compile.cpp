#include "core/api.hpp"
#include <iostream>

int main(int argc, char **argv) {
    if (argc != 2)
        return 2;
    try {
        auto lock = biosphere::compile(biosphere::read(argv[1]));
        std::cout << lock.dump() << '\n';
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
