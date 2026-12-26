// Diagnostic binary only. The ordinary workers compile without recorder hooks.
#include "compute/cpu/trace.hpp"
#include "engines/field/field.hpp"
#include "engines/hypergraph/hypergraph.hpp"
#include "engines/lattice/life.hpp"
#include <charconv>
#include <iostream>

int main(int argc, char **argv) {
    using namespace biosphere;
    if (argc != 4 && argc != 8)
        return 2;
    try {
        const std::string_view engine(argv[1]);
        if (argc == 8) {
            std::string_view mode(argv[4]);
            if (engine != "hg" || (mode != "sham" && mode != "suppress"))
                return 2;
            auto number = [](std::string_view text) {
                uint32_t value;
                auto end = text.data() + text.size();
                auto result = std::from_chars(text.data(), end, value);
                if (result.ec != std::errc{} || result.ptr != end)
                    throw std::runtime_error("invalid rewrite selector");
                return value;
            };
            trace::intervention = {number(argv[5]), number(argv[6]), number(argv[7]),
                                   mode == "suppress", false};
        }
        if (engine == "life")
            life::worker(argv[2], argv[3], life::cpu);
        else if (engine == "field")
            return field::worker(argv[2], argv[3], field::cpu);
        else if (engine == "hg")
            hypergraph::worker(argv[2], argv[3], hypergraph::cpu);
        else
            return 2;
        if (argc == 8 && !trace::intervention.found)
            throw std::runtime_error("rewrite target did not match");
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
