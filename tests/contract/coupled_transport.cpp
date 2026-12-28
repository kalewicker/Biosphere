#include "engines/coupled/transport.hpp"
#include <algorithm>
#include <stdexcept>

using namespace biosphere;
using namespace biosphere::transport;
static void check(bool ok) {
    if (!ok)
        throw std::runtime_error("transport contract failed");
}
template <class F> static void reject(F operation) {
    try {
        operation();
    } catch (const std::invalid_argument &) {
        return;
    }
    check(false);
}

int main() {
    field::Grid g{4, 4, {.125f, 0, 0, 0}};
    particle::Parameters p{{4, 4}, .25, .5};
    World w;
    w.cells.assign(16, {0, 0});
    w.cells[0].u = 3;
    w.particles = {{5, 2}, {{.25, .25}, {.75, .75}}, {{1, 0}, {-1, 0}}, {1, 1}, {.1, .1}, {1, 1},
                   {}};
    w.cargo = {0, 0};
    auto reversed = w;
    std::reverse(reversed.particles.ids.begin(), reversed.particles.ids.end());
    std::reverse(reversed.particles.position.begin(), reversed.particles.position.end());
    for (World *world : {&w, &reversed}) {
        auto row = settle(*world, g, 2);
        check(row.contested == 1 && row.deposits == 0 && row.withdrawals == 2 && row.loaded == 3 &&
              row.residual == 0 && world->cells[0].u == 0 &&
              world->cargo == std::vector<double>({1.5, 1.5}));
    }
    auto backend = field::cpu(g, w.cells);
    reject([&] { backend->replace({}); });
    reject([&] { exchange(w, *backend, g, p, 1); });
    check(w.particles.position[0].x == .25 && stock(w) == 3);
    // Two motion steps, including one seam crossing. Local cargo is deposited
    // into a diffused background before the next request can be filled.
    w.cells[0].u = 8;
    auto row = exchange(w, *backend, g, p, 2);
    check(w.particles.position[0].x == 1.25 && w.particles.position[1].x == 3.75);
    check(row.delivered == 3 && row.loaded == 4 && row.residual == 0 && stock(w) == 11);
    check(w.cells[0].u == 4 && w.cells[1].u == .5 && w.cells[3].u == .5 && w.cells[4].u == 1 &&
          w.cells[12].u == 1);
    // The next field update must read the settled state.
    exchange(w, *backend, g, p, 2);
    check(w.cells[0].u == 2.375 && stock(w) == 11);
    w.particles.ids[0] = w.particles.ids[1];
    reject([&] { settle(w, g, 2); });
    check(stock(w) == 11);
}
