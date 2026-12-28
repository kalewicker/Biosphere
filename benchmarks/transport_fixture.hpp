#pragma once
#include "engines/coupled/transport.hpp"
#include "core/api.hpp"
namespace biosphere::transport {
static World initial() {
    World w;
    for (int y = 0; y < 128; y++)
        for (int x = 0; x < 128; x++)
            w.cells.push_back({float(1 + x / 32 + y / 32) / 8, 0});
    auto &s = w.particles;
    for (int i = 0; i < 256; i++) {
        s.ids.push_back(i + 1);
        s.position.push_back(
            {double((i / 2) % 16 * 8) + .25 + .5 * (i % 2), double(i / 32 * 16) + .5});
        s.velocity.push_back({((i * 17) % 23 - 11) * .125, ((i * 7) % 19 - 9) * .125});
        s.mass.push_back(1);
        s.radius.push_back(.375);
        s.stiffness.push_back(2);
    }
    w.cargo.resize(256);
    return w;
}
static std::string fingerprint(const World &w) {
    std::string bytes;
    auto append = [&](const auto &v) {
        bytes.append(reinterpret_cast<const char *>(v.data()), v.size() * sizeof(v[0]));
    };
    append(w.cells);
    append(w.particles.ids);
    append(w.particles.position);
    append(w.particles.velocity);
    append(w.cargo);
    return digest(bytes);
}
} // namespace biosphere::transport
