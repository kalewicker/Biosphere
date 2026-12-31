#include "compute/api/particle.hpp"
#include "substrate.hpp"
#include <cmath>
#include <iostream>

namespace biosphere::particle {
void Device::solve(const std::vector<Contact> &contacts, std::vector<Vec> &forces) {
    const unsigned n = forces.size(), m = contacts.size();
    // Indices are bounded by twice (65536 pairs + 4096 bonds), exact in FP32.
    std::vector<float> data(8 * m + 5 * n + 1);
    std::vector<std::vector<int>> incidence(n);
    auto narrow = [](double v) {
        if (!std::isfinite(v) || std::abs(v) > 1e18 || (v != 0 && std::abs(v) < 1e-18))
            throw std::invalid_argument("particle force input outside FP32 profile");
        return static_cast<float>(v);
    };
    for (unsigned i = 0; i < m; ++i) {
        const auto &c = contacts[i];
        data[4*i] = narrow(c.displacement.x);
        data[4*i+1] = narrow(c.displacement.y);
        data[4*i+2] = narrow(c.rest);
        data[4*i+3] = narrow(c.stiffness);
        incidence[c.first].push_back(int(i+1));
        incidence[c.second].push_back(-int(i+1));
    }
    unsigned offset = 0;
    for (unsigned i = 0; i < n; ++i) {
        for (int index : incidence[i])
            data[4*m+n+1+offset++] = index;
        data[4*m+i+1] = offset;
    }
    peak = std::max(peak, data.size() * sizeof(float));
    execute(data, n, m);
    for (unsigned i = 0; i < n; ++i) {
        unsigned pos = 8*m+n+1+4*i;
        forces[i] = {double(data[pos]) + data[pos+2], double(data[pos+1]) + data[pos+3]};
    }
}
} // namespace biosphere::particle

int main(int argc, char **argv) {
    using namespace biosphere;
    try {
        if (argc != 2 && argc != 3)
            throw std::invalid_argument("expected a particle request");
        auto request = parse_json(read(argv[1], 32 * 1024 * 1024));
        Json previous;
        if (argc == 3)
            previous = parse_json(read(argv[2], 64 * 1024 * 1024));
        substrate::require(request.at("kind") == "particle" &&
                           request.contains("initial") == (argc == 2) &&
                           (argc == 2 || previous.at("kind") == "particle"));
        auto gpu = particle::accelerator();
        auto result = substrate::particles(request, previous, gpu.get(), gpu->backend);
        result["kind"] = "particle";
        result["placement"] = {{"backend", gpu->backend}, {"device", gpu->device},
                               {"runtime", gpu->runtime}, {"dispatches", gpu->dispatches},
                               {"device_buffer_bytes", gpu->peak}, {"group_width", gpu->width},
                               {"operation", "particle.force32.v1"}};
        std::cout << result.dump() << '\n';
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "biosphere: " << e.what() << '\n';
        return 2;
    }
}
