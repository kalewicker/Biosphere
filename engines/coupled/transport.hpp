#pragma once
#include "compute/api/field.hpp"
#include "engines/particle/system.hpp"
#include <vector>

namespace biosphere::transport {
// One unit square per field cell. A particle carries its last credit to
// the new site, deposits it, then requests another load for the next trip.
struct World {
    particle::State particles;
    std::vector<double> cargo;
    std::vector<field::Cell> cells;
};
struct Ledger {
    uint32_t deposits = 0, withdrawals = 0, contested = 0;
    double delivered = 0, loaded = 0, residual = 0;
};
double stock(const World &world);
Ledger settle(World &proposal, field::Grid grid, double capacity);
Ledger exchange(World &world, field::Backend &backend, field::Grid grid,
                const particle::Parameters &parameters, double capacity);
} // namespace biosphere::transport
