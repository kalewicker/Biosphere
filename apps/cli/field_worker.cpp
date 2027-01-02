#include "prepared.hpp"
#include "engines/field/field.hpp"
#include "grid_benchmark.hpp"
#include "io/storage/writer.hpp"
#include "probe.hpp"
#include <cmath>
#include <iostream>
static int dispatch_worker(int argc, char **argv) {
    using namespace biosphere::field;
#ifdef BIOSPHERE_ACCELERATOR
    auto &factory = accelerator;
#else
    auto &factory = cpu;
#endif
    try {
        if (argc == 4 && std::string_view(argv[1]) == "--benchmark") {
            std::cout << biosphere::grids::benchmark(factory, argv[2], argv[3]).dump() << '\n';
            return 0;
        }
#if defined(__APPLE__) && defined(BIOSPHERE_ACCELERATOR)
        auto &campaign = checked_metal;
#else
        auto &campaign = factory;
#endif
        if ((argc == 5 || argc == 6) && std::string_view(argv[1]) == "--preflight") {
            biosphere::Probe probe;
            Grid grid{static_cast<uint32_t>(std::stoul(argv[3])),
                      static_cast<uint32_t>(std::stoul(argv[4]))};
            if (grid.width < 3 || grid.height < 3 || grid.size() > 1024 * 1024)
                return 2;
            std::vector<Cell> initial(grid.size());
            initial[0] = {0.5f, 0.25f};
            auto backend = campaign(grid, initial);
            if (argc == 6)
                probe.cpu_threads = biosphere::configure_cpu_threads(
                    *backend, biosphere::parse_json(argv[5]), grid.height);
            if (backend->name != argv[2])
                return 1;
            auto cells = backend->step();
            if (backend->first_invalid != UINT32_MAX || !(std::abs(cells[0].u - 0.80625f) < 2e-6f &&
                  std::abs(cells[grid.width - 1].v - 0.02f) < 2e-6f && backend->completed == 1))
                return 1;
            return probe.report(argv[2], backend->device, {"field.gray_scott.step.v1", "readback"},
                                backend->device_validation);
        }
        if (argc != 3)
            return 2;
        return worker(argv[1], argv[2], campaign);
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
