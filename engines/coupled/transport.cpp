#include "transport.hpp"
#include <algorithm>
#include <cmath>
#include <map>
#include <stdexcept>

namespace biosphere::transport {
namespace {
void require(bool ok) {
    if (!ok)
        throw std::invalid_argument("invalid field/particle exchange");
}
} // namespace
double stock(const World &world) {
    double total = 0;
    for (auto c : world.cells) {
        require(std::isfinite(c.u) && c.u >= 0 && c.v == 0);
        total += c.u;
    }
    for (double v : world.cargo) {
        require(std::isfinite(v) && v >= 0);
        total += v;
    }
    return total;
}

Ledger settle(World &w, field::Grid g, double capacity) {
    const auto &s = w.particles;
    require(g.size() == w.cells.size() && w.cargo.size() == s.ids.size() &&
            s.position.size() == s.ids.size() && std::isfinite(capacity) && capacity > 0);
    double before = stock(w);
    std::map<particle::Id, size_t> slots;
    for (size_t i = 0; i < s.ids.size(); ++i)
        require(slots.emplace(s.ids[i], i).second && w.cargo[i] <= capacity);
    std::map<size_t, std::vector<size_t>> groups;
    for (auto [id, i] : slots) {
        auto v = s.position[i];
        require(v.x >= 0 && v.x < g.width && v.y >= 0 && v.y < g.height);
        groups[size_t(v.y) * g.width + size_t(v.x)].push_back(i);
    }
    Ledger row;
    auto next = w.cells;
    auto loads = w.cargo;
    for (auto &[cell, agents] : groups) {
        double available = w.cells[cell].u;
        for (auto i : agents) {
            available += w.cargo[i];
            row.delivered += w.cargo[i];
            row.deposits += w.cargo[i] > 0;
        }
        double demand = capacity * agents.size();
        require(std::isfinite(demand) && std::isfinite(available));
        row.contested += agents.size() > 1 && available < demand;
        double amount = std::min(available, demand);
        for (auto i : agents) {
            loads[i] = std::min(capacity, amount / agents.size());
            row.loaded += loads[i];
            row.withdrawals += loads[i] > 0;
        }
        next[cell].u = static_cast<float>(available - amount);
        require(std::isfinite(next[cell].u));
    }
    w.cells.swap(next);
    w.cargo.swap(loads);
    row.residual = stock(w) - before;
    return row;
}

Ledger exchange(World &w, field::Backend &backend, field::Grid g, const particle::Parameters &p,
                double capacity) {
    require(p.periodic && p.extent.x == g.width && p.extent.y == g.height && g.rates.feed == 0 &&
            g.rates.kill == 0 && w.cells.size() == g.size());
    // The committed host world is authoritative. Discard backend scratch on failure.
    World next;
    next.particles = particle::advance(particle::advance(w.particles, p), p);
    next.cargo = w.cargo;
    stock(w);
    backend.replace(w.cells);
    auto cells = backend.step();
    next.cells.assign(cells.begin(), cells.end());
    auto row = settle(next, g, capacity);
    w = std::move(next);
    return row;
}
} // namespace biosphere::transport
