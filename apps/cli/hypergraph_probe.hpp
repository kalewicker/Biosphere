#pragma once
#include "probe.hpp"
#include "engines/hypergraph/hypergraph.hpp"

namespace biosphere::hypergraph {
inline int preflight(Factory &factory, const char *requested, const char *threads = nullptr) {
    biosphere::Probe probe;
    auto backend = factory();
    if (threads)
        probe.cpu_threads = configure_cpu_threads(*backend, parse_json(threads));
    Edges test = {{10, 0, 1, 2}, {20, 2, 3, 4}, {30, 2, 5, 6}};
    if (backend->name != requested)
        return 1;
    auto batch = backend->apply(test, false, 31);
    if (batch.marks.at(1) != accepted || batch.marks.at(2) != rejected ||
        batch.output.at(0).b != 3)
        return 1;
    auto growth = backend->apply(test, true, 31);
    if (growth.output.size() != 6 || growth.output.back().id != 36)
        return 1;
    return probe.report(requested, backend->device,
                        {"swap_middle", "double_live", "readback"});
}
} // namespace biosphere::hypergraph
