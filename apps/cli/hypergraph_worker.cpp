#include "probe.hpp"
#include "engines/hypergraph/hypergraph.hpp"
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
        if (argc == 5 && std::string_view(argv[1]) == "--preflight") {
            biosphere::Probe probe;
            auto backend = factory();
            Edges test = {{10, 0, 1, 2}, {20, 2, 3, 4}, {30, 2, 5, 6}};
            if (backend->name != argv[2])
                return 1;
            auto batch = backend->apply(test, false, 31);
            if (batch.marks.at(1) != accepted || batch.marks.at(2) != rejected ||
                batch.output.at(0).b != 3)
                return 1;
            auto growth = backend->apply(test, true, 31);
            if (growth.output.size() != 6 || growth.output.back().id != 36)
                return 1;
            return probe.report(argv[2], backend->device,
                                {"swap_middle", "double_live", "readback"});
        }
        if (argc != 3)
            return 2;
        worker(argv[1], argv[2], factory);
    } catch (const std::exception &e) {
        return biosphere::storage::failure(e);
    }
}
