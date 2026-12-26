// Diagnostic binary only. The ordinary workers compile without recorder hooks.
#include "engines/field/field.hpp"
#include "engines/hypergraph/hypergraph.hpp"
#include "engines/lattice/life.hpp"
#include <iostream>

int main(int argc, char **argv) {
    using namespace biosphere;
    if (argc != 4)
        return 2;
    try {
        const std::string_view engine(argv[1]);
        if (engine == "life")
            life::worker(argv[2], argv[3], life::cpu);
        else if (engine == "field")
            return field::worker(argv[2], argv[3], field::cpu);
        else if (engine == "hg")
            hypergraph::worker(argv[2], argv[3], hypergraph::cpu);
        else
            return 2;
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
