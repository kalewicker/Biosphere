#include "benchmarks/transport_fixture.hpp"
#include <algorithm>
#include <cmath>
#include <iostream>

using namespace biosphere;
using namespace biosphere::transport;
int main(int argc, char **argv) {
    if (argc != 2)
        return 2;
    auto w = initial();
    field::Grid g{128, 128, {.16f, .08f, 0, 0}};
    particle::Parameters p{{128, 128}, 1, .125};
#ifdef BIOSPHERE_ACCELERATOR
    auto device = field::accelerator(g, w.cells);
#else
    auto device = field::cpu(g, w.cells);
#endif
    if (device->name != argv[1])
        return 1;
    std::vector<double> field, cargo(256);
    for (auto cell : w.cells)
        field.push_back(cell.u);
    double field_error = 0, cargo_error = 0;
    std::string trace;
    for (int tick = 0; tick < 180; ++tick) {
        exchange(w, *device, g, p, .75);
        trace += fingerprint(w);
        // Independent FP64 diffusion and clearing on the measured particle path.
        std::vector<double> next(field.size());
        for (int i = 0; i < 128 * 128; ++i) {
            int x = i % 128, y = i / 128;
            auto sample = [&](int dx, int dy) {
                return field[(y + dy + 128) % 128 * 128 + (x + dx + 128) % 128];
            };
            next[i] = .36 * field[i] +
                      .16 * (sample(0, -1) + sample(0, 1) + sample(-1, 0) + sample(1, 0));
        }
        std::vector<int> count(field.size()), sites;
        for (auto v : w.particles.position) {
            int site = int(v.y) * 128 + int(v.x);
            next[site] += cargo[sites.size()];
            ++count[site];
            sites.push_back(site);
        }
        for (size_t i = 0; i < sites.size(); ++i) {
            int site = sites[i];
            cargo[i] = std::min(.75, next[site] / count[site]);
            cargo_error = std::max(cargo_error, std::abs(cargo[i] - w.cargo[i]));
        }
        for (size_t i = 0; i < field.size(); ++i) {
            field[i] = std::max(0., next[i] - .75 * count[i]);
            field_error = std::max(field_error, std::abs(field[i] - w.cells[i].u));
        }
    }
    Json report = {{"backend", device->name},
                   {"trajectory", digest(trace)},
                   {"max_field_error", field_error},
                   {"max_cargo_error", cargo_error}};
    std::cout << report.dump() << '\n';
    return field_error <= 1e-5 && cargo_error <= 1e-5 ? 0 : 1;
}
