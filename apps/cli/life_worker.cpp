#include "engines/lattice/life.hpp"
#include <iostream>
int main(int argc, char **argv) {
    if (argc != 3)
        return 2;
    try {
        biosphere::life::worker(argv[1], argv[2]);
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
