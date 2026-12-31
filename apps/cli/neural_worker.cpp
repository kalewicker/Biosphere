#include "compute/api/neural.hpp"
#include "substrate.hpp"
#include <algorithm>
#include <cmath>
#include <iostream>

namespace biosphere::neural {
void Device::step(Network &net, std::span<const double> input, std::span<const double> modulation) {
    const unsigned n = net.nodes.size(), m = net.links.size();
    const bool learn = !modulation.empty();
    substrate::require(input.size() == n && (!learn || modulation.size() == n) &&
                       net.tick < UINT64_MAX && net.work <= UINT64_MAX - m);
    auto narrow = [](double value) {
        if (!std::isfinite(value) || std::abs(value) > std::numeric_limits<float>::max() ||
            (value && std::abs(value) < std::numeric_limits<float>::min()))
            throw std::invalid_argument("neural input outside normal FP32 range");
        return float(value);
    };
    std::vector<float> data(11*n + 6*m + 1 + net.history.size());
    auto edges = data.data() + 11*n;
    edges[6*m] = learn ? narrow(net.rule.eta) : 0;
    std::transform(net.history.begin(), net.history.end(), edges + 6*m + 1, narrow);
    for (unsigned i = 0; i < n; ++i) {
        auto u = data.data() + 11*i;
        const auto &node = net.nodes[i];
        u[0] = net.offsets[i];
        u[1] = net.offsets[i+1];
        u[2] = narrow(node.bias);
        u[3] = narrow(input[i]);
        u[4] = narrow(node.gain);
        u[5] = narrow(node.alpha);
        u[6] = narrow(node.activity);
        u[7] = unsigned(node.activation);
        u[8] = learn ? narrow(modulation[i]) : 0;
        fan_in = std::max(fan_in, net.offsets[i+1] - net.offsets[i]);
        for (unsigned j = net.offsets[i]; j < net.offsets[i+1]; ++j) {
            auto e = edges + 6*j;
            const auto &link = net.links[j];
            auto slot = (net.tick % net.depth + net.depth - link.delay) % net.depth;
            e[0] = i;
            e[1] = net.tick - net.since[j] < link.delay ? -1.0f : float(slot*n + net.sources[j]);
            e[2] = narrow(link.weight);
            e[3] = link.plastic;
        }
    }
    peak = std::max(peak, data.size() * sizeof(float));
    ring = net.history.size() * sizeof(float);
    execute(data, n, m, learn);
    // Validate the full result before publishing any new ring slots or weights.
    for (unsigned i = 0; i < n; ++i) {
        narrow(data[11*i+9]);
        narrow(data[11*i+10]);
    }
    if (learn) {
        auto updates = net.links;
        uint64_t count = 0;
        for (unsigned j = 0; j < m; ++j) {
            auto &link = updates[j];
            if (!link.plastic)
                continue;
            link.trace = narrow(edges[6*j+4]);
            double raw = link.weight + narrow(edges[6*j+5]);
            link.weight = std::clamp(raw, net.rule.low, net.rule.high);
            narrow(link.weight);
            count += raw != link.weight;
        }
        substrate::require(count <= UINT64_MAX - net.clips);
        net.clips += count;
        net.links.swap(updates);
    }
    net.work += m;
    ++net.tick;
    for (unsigned i = 0; i < n; ++i)
        net.nodes[i].activity = net.history[(net.tick % net.depth)*n+i] = data[11*i+10];
}
} // namespace biosphere::neural

int main(int argc, char **argv) {
    using namespace biosphere;
    try {
        substrate::require(argc == 2 || argc == 3);
        auto request = parse_json(read(argv[1], 32 * 1024 * 1024));
        Json previous;
        if (argc == 3)
            previous = parse_json(read(argv[2], 64 * 1024 * 1024));
        substrate::require(request.at("kind") == "neural" &&
                           request.contains("initial") == (argc == 2) &&
                           (argc == 2 || previous.at("kind") == "neural"));
        auto gpu = neural::accelerator();
        auto result = substrate::neural_steps(request, previous, gpu.get());
        result["kind"] = "neural";
        result["placement"] = {{"backend", gpu->backend}, {"device", gpu->device},
                               {"runtime", gpu->runtime}, {"dispatches", gpu->dispatches},
                               {"device_buffer_bytes", gpu->peak}, {"group_width", gpu->width},
                               {"delay_bytes", gpu->ring}, {"max_fan_in", gpu->fan_in},
                               {"operation", "neural.sparse32.v1"}};
        std::cout << result.dump() << '\n';
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "biosphere: " << e.what() << '\n';
        return 2;
    }
}
