#include "prepared.hpp"
#include "cadence.hpp"
#include "grid_benchmark.hpp"
#include "probe.hpp"
#ifndef BIOSPHERE_ACCELERATOR
#include "counterfactual.hpp"
#endif
#include "endurance.hpp"
#include "engines/lattice/life.hpp"
#include "io/storage/writer.hpp"
#include "sdk/host/expression.hpp"
#include "sdk/host/rule.hpp"
#include <iostream>

static int dispatch_worker(int argc, char **argv) {
    using namespace biosphere::life;
#ifdef BIOSPHERE_ACCELERATOR
    auto &factory = accelerator;
#else
    auto &factory = cpu;
#endif
    try {
        if (argc == 5 && (std::string_view(argv[1]) == "--cadence" ||
                          std::string_view(argv[1]) == "--cadence-restore")) {
            std::cout << biosphere::cadence::run(factory, argv[2], argv[3], argv[4],
                                                 std::string_view(argv[1]) == "--cadence-restore")
                             .dump()
                      << '\n';
            return 0;
        }
        if (argc == 4 && std::string_view(argv[1]) == "--benchmark") {
            std::cout << biosphere::grids::benchmark(factory, argv[2], argv[3]).dump() << '\n';
            return 0;
        }
#ifndef BIOSPHERE_ACCELERATOR
        if (argc == 3 && std::string_view(argv[1]) == "--counterfactual") {
            counterfactual(argv[2]);
            return 0;
        }
#endif
        if ((argc == 4 || argc == 5) && std::string_view(argv[1]) == "--endurance") {
            std::cout << endurance(factory, argv[2], argv[3], argc == 5 ? argv[4] : nullptr).dump() << '\n';
            return 0;
        }
        if (argc == 5 && std::string_view(argv[1]) == "--expression") {
            std::cout << biosphere::sdk::run_expression(argv[2], argv[3], argv[4], factory).dump()
                      << '\n';
            return 0;
        }
        if (argc == 4 && std::string_view(argv[1]) == "--rule") {
            std::cout << biosphere::sdk::portable(argv[2], argv[3], factory).dump() << '\n';
            return 0;
        }
        if ((argc == 5 || argc == 6) && std::string_view(argv[1]) == "--preflight") {
            biosphere::Probe probe;
            Grid grid{static_cast<uint32_t>(std::stoul(argv[3])),
                      static_cast<uint32_t>(std::stoul(argv[4])), Boundary::fixed_zero};
            if (grid.width < 3 || grid.height < 3 || grid.size() > 16 * 1024 * 1024)
                return 2;
            // Exercise the actual pipeline and allocation size before accepting a campaign.
            std::vector<uint8_t> cells(grid.size());
            cells[0] = cells[1] = cells[grid.width] = 1;
            auto backend = factory(grid, cells);
            if (argc == 6)
                probe.cpu_threads = biosphere::configure_cpu_threads(
                    *backend, biosphere::parse_json(argv[5]), grid.height);
            if (backend->name() != argv[2] || backend->count() != 3)
                return 1;
            backend->step();
            if (backend->count() != 4 || backend->cells()[grid.width + 1] != 1 ||
                backend->receipt().steps != 1)
                return 1;
            return probe.report(argv[2], backend->receipt().device,
                                {"lattice.life.step.v1", "lattice.life.count.v1", "readback"});
        }
        if (argc != 3)
            return 2;
        worker(argv[1], argv[2], factory);
    } catch (const std::exception &e) {
        return biosphere::storage::failure(e);
    }
    return 0;
}

int main(int argc, char **argv) {
#if defined(__APPLE__) && defined(BIOSPHERE_ACCELERATOR)
    if (argc == 5 && std::string_view(argv[1]) == "--prepare")
        return biosphere::prepared_main(argv, dispatch_worker);
#endif
    return dispatch_worker(argc, argv);
}
