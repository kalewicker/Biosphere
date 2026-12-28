#include "apps/viewer/transport.hpp"
#include "transport_fixture.hpp"
#include <chrono>
#include <cmath>
#include <iostream>

using namespace biosphere;
using namespace biosphere::transport;
using Clock = std::chrono::steady_clock;
static int64_t ns(Clock::time_point start) {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start).count();
}
static Json run(field::Factory &factory, std::string_view backend, std::string_view mode) {
    if (mode != "headless" && mode != "viewer" && mode != "software")
        throw std::runtime_error("expected headless, viewer or software");
    auto start = Clock::now();
    field::Grid grid{128, 128, {.16f, .08f, 0, 0}};
    particle::Parameters params{{128, 128}, 1, .125};
    auto w = initial();
    auto device = factory(grid, w.cells);
    if (device->name != backend)
        throw std::runtime_error("incorrect field backend");
    Viewer viewer;
    if (mode != "headless")
        viewer.open(mode == "software");
    const double baseline = stock(w);
    auto setup = ns(start);
    Json rows = Json::array();
    std::string trace;
    start = Clock::now();
    for (unsigned i = 0; i < 180; i++) {
        auto begin = Clock::now();
        auto row = exchange(w, *device, grid, params, .75);
        auto compute = ns(begin);
        auto committed = Clock::now();
        if (mode != "headless")
            viewer.draw(w);
        auto latency = mode == "headless" ? 0 : ns(committed);
        double residual = stock(w) - baseline;
        if (std::abs(residual) > 0.01 || std::abs(row.residual) > 0.0001)
            throw std::runtime_error("resource drift exceeds B07 tolerance");
        trace += fingerprint(w);
        rows.push_back({compute, latency, row.deposits, row.withdrawals, row.contested,
                        row.delivered, row.loaded, row.residual, residual});
    }
    auto elapsed = ns(start);
    if (device->completed != 180)
        throw std::runtime_error("missing field step");
    return {{"device", device->device},  {"runtime", device->runtime},
            {"renderer", viewer.driver}, {"setup_ns", setup},
            {"elapsed_ns", elapsed},     {"trajectory", digest(trace)},
            {"initial", baseline},       {"rows", rows}};
}
int main(int argc, char **argv) {
    if (argc != 3)
        return 2;
    try {
#ifdef BIOSPHERE_ACCELERATOR
        auto &factory = field::accelerator;
#else
        auto &factory = field::cpu;
#endif
        std::cout << run(factory, argv[1], argv[2]).dump() << '\n';
        return 0;
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
