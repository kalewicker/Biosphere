#include "compute/api/recursive.hpp"
#include "engines/recursive/arena.hpp"
#include <algorithm>
#include <iostream>

namespace biosphere::recursive {
class Frontier final : public Provider {
    std::unique_ptr<Device> gpu = accelerator();
    unsigned nodes = 0, bytes = 0, growth = 0, gathers = 0;

  public:
    void grow(std::vector<Node> &rows, uint32_t start, uint32_t end, uint32_t budget) override {
        nodes = (2u << end) + 1;
        bytes = (nodes + std::min(budget, window)) * sizeof(Node);
        gpu->allocate(bytes);
        gpu->upload(0, rows.data(), rows.size() * sizeof(Node));
        for (unsigned g = start; g < end; ++g) {
            gpu->dispatch(nodes, 1u << g, g + 1);
            ++growth;
        }
        if (start < end) {
            std::vector<Node> next(nodes);
            gpu->download(0, next.data(), nodes * sizeof(Node));
            rows.swap(next);
        }
    }
    void gather(std::span<Node> batch) override {
        unsigned offset = nodes * sizeof(Node);
        if (batch.empty() || batch.size_bytes() > bytes - offset)
            throw std::runtime_error("recursive query exceeds scratch capacity");
        gpu->upload(offset, batch.data(), batch.size_bytes());
        gpu->dispatch(nodes, batch.size(), 0);
        gpu->download(offset, batch.data(), batch.size_bytes());
        ++gathers;
    }
    Json placement() const override {
        return {{"backend", gpu->backend}, {"device", gpu->device}, {"runtime", gpu->runtime},
                {"operation", "recursive.frontier.v1"}, {"group_width", gpu->width},
                {"dispatches", growth + gathers}, {"growth_dispatches", growth},
                {"gather_dispatches", gathers}, {"device_buffer_bytes", bytes}};
    }
};
} // namespace biosphere::recursive

int main(int argc, char **argv) {
    using namespace biosphere;
    try {
        if ((argc != 3 && argc != 4) || !*argv[2] || (argc == 4 && !*argv[3]))
            throw std::invalid_argument("expected recursive plan, output and optional parent");
        recursive::Frontier provider;
        auto report = recursive::run(parse_json(read(argv[1])), argv[2], argc == 4 ? argv[3] : "",
                                     &provider);
        std::cout << report.dump() << '\n';
        return report.at("stop_reason") == "horizon" ? 0 : 1;
    } catch (const std::exception &e) {
        std::cerr << "biosphere: " << e.what() << '\n';
        return 2;
    }
}
