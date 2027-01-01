// Same backend factories as the workers, without campaign services.
#include "engines/field/field.hpp"
#include "engines/lattice/life.hpp"
#include <chrono>
#include <iostream>

using namespace biosphere;
using Clock = std::chrono::steady_clock;

#ifdef MINIMAL_LIFE
namespace engine = biosphere::life;
#else
namespace engine = biosphere::field;
#endif
#ifdef BIOSPHERE_ACCELERATOR
using engine::accelerator;
static auto &create_backend = accelerator;
#else
static auto &create_backend = engine::cpu;
#endif

int main(int argc, char **argv) {
    const bool smoke = argc == 2 && std::string_view(argv[1]) == "--smoke";
#ifdef MINIMAL_LIFE
    const bool extended = argc == 2 && std::string_view(argv[1]) == "--long";
#else
    constexpr bool extended = false;
#endif
    if (!smoke && !extended && argc != 1)
        return 2;
    const unsigned steps = smoke ? 8 : (extended ? 4096 : 256);
    auto rows = Json::array();
#ifdef MINIMAL_LIFE
    const unsigned width = smoke ? 16 : 496;
    for (auto boundary : {life::Boundary::periodic, life::Boundary::fixed_zero}) {
        life::Grid grid{width, width, boundary};
        std::vector<uint8_t> initial(grid.size());
        for (auto index : {1u, width + 2, width * 2, width * 2 + 1, width * 2 + 2})
            initial[index] = 1;
        auto backend = create_backend(grid, initial);
        auto start = Clock::now();
        for (unsigned t = 0; t < steps; ++t)
            backend->step();
        auto cells = backend->cells();
        auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start);
        rows.push_back({{"treatment", boundary == life::Boundary::periodic ? "torus" : "wall"},
                        {"backend", backend->name()},
                        {"device", backend->receipt().device},
                        {"steps", backend->receipt().steps},
                        {"kernel_ns", ns.count()},
                        {"sha256", digest(life::snapshot(grid, steps, cells))}});
    }
#else
    const unsigned width = smoke ? 16 : 352;
    field::Grid grid{width, width};
    std::vector<field::Cell> initial(grid.size());
    initial[(width + 1) * (width / 2)] = {0.5f, 0.25f};
    auto backend = create_backend(grid, initial);
    std::span<const field::Cell> cells;
    auto start = Clock::now();
    for (unsigned t = 0; t < steps; ++t)
        cells = backend->step();
    auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start);
    rows.push_back({{"treatment", "periodic"},
                    {"backend", backend->name},
                    {"device", backend->device},
                    {"steps", backend->completed},
                    {"kernel_ns", ns.count()},
                    {"sha256", digest(field::snapshot(grid, steps, cells))}});
#endif
    std::cout << rows.dump() << '\n';
}
