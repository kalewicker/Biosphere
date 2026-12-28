#include "engines/particle/system.hpp"
#include <algorithm>
#include <cmath>
#include <set>
#include <stdexcept>

using namespace biosphere::particle;
void check(bool ok) {
    if (!ok)
        throw std::runtime_error("particle contract failure");
}
void close(double a, double b) { check(std::abs(a - b) < 1e-11); }
Vec momentum(const State &s) {
    Vec sum{};
    for (size_t i = 0; i < s.ids.size(); ++i) {
        sum.x += s.mass[i] * s.velocity[i].x;
        sum.y += s.mass[i] * s.velocity[i].y;
    }
    return sum;
}
void oracle(const State &s, Parameters p) {
    std::set<std::pair<Id, Id>> pairs;
    std::vector<Vec> forces(s.ids.size());
    for (size_t i = 0; i < s.ids.size(); ++i)
        for (size_t j = 0; j < s.ids.size(); ++j) {
            if (s.ids[i] >= s.ids[j])
                continue;
            double x = s.position[j].x - s.position[i].x, y = s.position[j].y - s.position[i].y;
            if (p.periodic) {
                x = std::remainder(x, p.extent.x);
                y = std::remainder(y, p.extent.y);
            }
            double r = std::sqrt(x * x + y * y);
            if (r > p.cutoff)
                continue;
            pairs.emplace(s.ids[i], s.ids[j]);
            double k = std::min(s.stiffness[i], s.stiffness[j]);
            double scale = k * std::max(0., s.radius[i] + s.radius[j] - r) / r;
            forces[i].x -= scale * x;
            forces[i].y -= scale * y;
            forces[j].x += scale * x;
            forces[j].y += scale * y;
        }
    auto found = evaluate(s, p);
    check(std::equal(pairs.begin(), pairs.end(), found.pairs.begin(), found.pairs.end()));
    for (size_t i = 0; i < s.ids.size(); ++i) {
        close(found.forces[i].x, forces[i].x);
        close(found.forces[i].y, forces[i].y);
    }
}
template <class Error> void reject(const State &s, Parameters p) {
    try {
        advance(s, p);
    } catch (const std::exception &error) {
        check(dynamic_cast<const Error *>(&error) != nullptr);
        return;
    }
    check(false);
}
int main() {
    State s;
    for (int i = 0; i < 17; ++i) {
        s.ids.push_back(100 + (i * 13) % 17);
        s.position.push_back({std::fmod(i * 2.43, 10.), std::fmod(i * 1.67, 7.)});
        s.velocity.push_back({i * .012, -i * .021});
        s.mass.push_back(1. + i);
        s.radius.push_back(.7 + i * .02);
        s.stiffness.push_back(2 + i * .25);
    }
    s.position[0] = {.1, 1};
    s.position[1] = {9.9, 1};
    s.position[2] = {.1, 6.9};
    s.position[3] = {9.9, .1};
    for (double cutoff : {.21, 1.9, 4.1, 12.})
        for (bool periodic : {true, false})
            oracle(s, {{10, 7}, cutoff, .01, periodic});
    Parameters p{{10, 7}, 2, .01};
    // A dense pile has 136 unordered pairs. Refuse the last one before integration.
    State dense = s;
    std::fill(dense.position.begin(), dense.position.end(), Vec{1, 1});
    reject<std::length_error>(dense, {{10, 7}, 2, .01, true, 135});
    check(evaluate(dense, {{10, 7}, 2, .01, true, 136}).coincident == 136);
    auto initial = momentum(s);
    s.bonds = {{101, 105, 1., 2.}, {108, 102, 2., 4.}};
    for (int t = 0; t < 500; ++t)
        s = advance(s, p);
    close(momentum(s).x, initial.x);
    close(momentum(s).y, initial.y);
    State ring{{7, 11}, {{.1, 0}, {9.9, 0}}, {{0, 0}, {0, 0}}, {1, 2}, {.25, .25}, {2, 3}, {}};
    auto next = advance(ring, p);
    close(next.velocity[0].x, .006);
    close(next.position[0].x, .10006);
    close(next.velocity[1].x, -.003);
    ring.position[1] = {3.1, 0};
    ring.bonds = {{11, 7, 2, 3}};
    auto spring = evaluate(ring, p);
    check(spring.pairs.empty());
    close(spring.forces[0].x, 3);
    ring.bonds.push_back({7, 11, 2, 3});
    reject<std::invalid_argument>(ring, p);
    ring.bonds.clear();
    ring.position[1] = ring.position[0];
    auto contact = evaluate(ring, p);
    check(contact.coincident == 1);
    close(contact.forces[0].x, -1);
    close(contact.forces[1].x, 1);
    std::swap(ring.ids[0], ring.ids[1]);
    close(evaluate(ring, p).forces[0].x, 1);
    p.pair_cap = 0;
    reject<std::length_error>(ring, p);
    check(ring.position[0].x == .1);
    p.pair_cap = 1;
    ring.ids[0] = ring.ids[1];
    reject<std::invalid_argument>(ring, p);
    ring.ids[0] = 11;
    for (double m : {0., -1.}) {
        ring.mass[0] = m;
        reject<std::invalid_argument>(ring, p);
    }
}
