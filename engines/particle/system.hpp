#pragma once
#include <cstddef>
#include <cstdint>
#include <utility>
#include <vector>

namespace biosphere::particle {
using Id = uint64_t;
struct Vec {
    double x, y;
};
struct Bond {
    Id a, b;
    double rest, stiffness;
};
struct State {
    std::vector<Id> ids;
    std::vector<Vec> position, velocity;
    std::vector<double> mass, radius, stiffness;
    std::vector<Bond> bonds;
};
struct Parameters {
    Vec extent;
    double cutoff, dt;
    bool periodic = true;
    uint32_t pair_cap = 65536;
};
struct Interaction {
    std::vector<std::pair<Id, Id>> pairs;
    std::vector<Vec> forces; // In state storage order.
    uint32_t coincident = 0;
};
struct Contact {
    std::size_t first, second;
    Vec displacement;
    double rest, stiffness;
};
struct ForceProvider {
    virtual ~ForceProvider() = default;
    virtual void solve(const std::vector<Contact> &, std::vector<Vec> &) = 0;
};
Interaction evaluate(const State &, const Parameters &, ForceProvider * = nullptr);
State advance(const State &, const Parameters &, Interaction *observed = nullptr,
              ForceProvider *provider = nullptr);
} // namespace biosphere::particle
