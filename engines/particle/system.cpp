#include "system.hpp"
#include <algorithm>
#include <cmath>
#include <map>
#include <set>
#include <stdexcept>

namespace biosphere::particle {
namespace {
void require(bool ok) {
    if (!ok)
        throw std::invalid_argument("invalid particle geometry, identity or coefficient");
}
bool finite(Vec v) { return std::isfinite(v.x) && std::isfinite(v.y); }
bool positive(double x) { return std::isfinite(x) && x > 0; }
double image(double d, double length) {
    if (d > length / 2)
        return d - length;
    if (d < -length / 2)
        return d + length;
    return d;
}
double wrap(double x, double length) {
    double r = std::fmod(x, length);
    if (r < 0)
        r += length;
    return r == length ? 0 : r;
}
} // namespace

Interaction evaluate(const State &s, const Parameters &p, ForceProvider *provider) {
    const auto n = s.ids.size();
    require(n <= 65536 && s.position.size() == n && s.velocity.size() == n && s.mass.size() == n &&
            s.radius.size() == n && s.stiffness.size() == n && s.bonds.size() <= 65536 &&
            positive(p.extent.x) && positive(p.extent.y) && positive(p.cutoff) && positive(p.dt));
    // Bins at least as wide as the cutoff. Deduplicate wrapped cells on small tori.
    auto bins = [&](double length) {
        return int(std::clamp(std::ceil(length / p.cutoff) - 1, 1., 65536.));
    };
    int nx = bins(p.extent.x), ny = bins(p.extent.y);
    using Cell = std::pair<int, int>;
    auto cell = [&](Vec v) -> Cell {
        return {std::min(nx - 1, int(v.x / p.extent.x * nx)),
                std::min(ny - 1, int(v.y / p.extent.y * ny))};
    };
    std::map<Cell, std::vector<Id>> index;
    std::map<Id, size_t> slots;
    for (size_t i = 0; i < n; ++i) {
        auto v = s.position[i];
        require(v.x >= 0 && v.x < p.extent.x && v.y >= 0 && v.y < p.extent.y &&
                finite(s.velocity[i]) && positive(s.mass[i]) && positive(s.radius[i]) &&
                positive(s.stiffness[i]) && slots.emplace(s.ids[i], i).second);
        index[cell(v)].push_back(s.ids[i]);
    }
    Interaction out;
    out.forces.resize(n);
    auto delta = [&](size_t i, size_t j) {
        Vec d{s.position[j].x - s.position[i].x, s.position[j].y - s.position[i].y};
        if (p.periodic)
            d = {image(d.x, p.extent.x), image(d.y, p.extent.y)};
        return d;
    };
    std::vector<Contact> contacts;
    auto apply = [&](size_t i, size_t j, Vec d, double rest, double stiffness) {
        if (provider) {
            contacts.push_back({i, j, d, rest, stiffness});
            return;
        }
        double distance = std::hypot(d.x, d.y);
        // The lower ID takes the negative x direction on coincident repulsion.
        Vec unit = distance == 0 ? Vec{1, 0} : Vec{d.x / distance, d.y / distance};
        double f = stiffness * (distance - rest);
        out.forces[i].x += f * unit.x;
        out.forces[i].y += f * unit.y;
        out.forces[j].x -= f * unit.x;
        out.forces[j].y -= f * unit.y;
        if (!finite(out.forces[i]) || !finite(out.forces[j]))
            throw std::overflow_error("nonfinite particle force");
    };
    for (auto [a, i] : slots) {
        auto [x, y] = cell(s.position[i]);
        std::set<Cell> nearby;
        for (int dx = -1; dx <= 1; ++dx)
            for (int dy = -1; dy <= 1; ++dy)
                nearby.emplace(p.periodic ? (x + dx + nx) % nx : x + dx,
                               p.periodic ? (y + dy + ny) % ny : y + dy);
        for (auto key : nearby) {
            auto it = index.find(key);
            if (it == index.end())
                continue;
            for (Id b : it->second) {
                if (b <= a)
                    continue;
                auto d = delta(i, slots.at(b));
                if (std::hypot(d.x, d.y) > p.cutoff)
                    continue;
                if (out.pairs.size() >= p.pair_cap)
                    throw std::length_error("particle pair budget exceeded");
                out.pairs.emplace_back(a, b);
            }
        }
    }
    std::sort(out.pairs.begin(), out.pairs.end());
    for (auto [a, b] : out.pairs) {
        auto i = slots.at(a), j = slots.at(b);
        auto d = delta(i, j);
        if (d.x == 0 && d.y == 0)
            ++out.coincident;
        double rest = s.radius[i] + s.radius[j];
        if (std::hypot(d.x, d.y) < rest)
            apply(i, j, d, rest, std::min(s.stiffness[i], s.stiffness[j]));
    }
    std::map<std::pair<Id, Id>, Bond> springs;
    for (auto bond : s.bonds) {
        require(bond.a != bond.b && slots.contains(bond.a) && slots.contains(bond.b) &&
                positive(bond.rest) && positive(bond.stiffness) &&
                springs.emplace(std::minmax(bond.a, bond.b), bond).second);
    }
    for (auto &[ids, bond] : springs) {
        auto i = slots.at(ids.first), j = slots.at(ids.second);
        apply(i, j, delta(i, j), bond.rest, bond.stiffness);
    }
    if (provider) {
        provider->solve(contacts, out.forces);
        require(out.forces.size() == n);
        for (auto force : out.forces)
            if (!finite(force))
                throw std::overflow_error("nonfinite particle force");
    }
    return out;
}

State advance(const State &s, const Parameters &p, Interaction *observed,
              ForceProvider *provider) {
    auto interactions = evaluate(s, p, provider);
    State next = s;
    for (size_t i = 0; i < s.ids.size(); ++i) {
        auto &v = next.velocity[i];
        auto &x = next.position[i];
        auto f = interactions.forces[i];
        v.x += p.dt * f.x / s.mass[i];
        v.y += p.dt * f.y / s.mass[i];
        x.x += p.dt * v.x;
        x.y += p.dt * v.y;
        if (!finite(v) || !finite(x))
            throw std::overflow_error("particle update overflow");
        if (p.periodic)
            x = {wrap(x.x, p.extent.x), wrap(x.y, p.extent.y)};
        else if (x.x < 0 || x.y < 0 || x.x >= p.extent.x || x.y >= p.extent.y)
            throw std::domain_error("particle left fixed domain");
    }
    if (observed)
        *observed = std::move(interactions);
    return next;
}
} // namespace biosphere::particle
