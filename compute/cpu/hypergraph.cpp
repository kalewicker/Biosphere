#include "compute/api/hypergraph.hpp"
#include "compute/api/adjacency.hpp"
#include <algorithm>
#include <array>
namespace biosphere::hypergraph {
namespace {
bool matches(Edge left, Edge right) {
    if (left.c != right.a || left.b >= right.b)
        return false;
    std::array nodes{left.a, left.b, left.c, right.b, right.c};
    std::sort(nodes.begin(), nodes.end());
    return std::adjacent_find(nodes.begin(), nodes.end()) == nodes.end();
}
class Cpu final : public Backend {
  public:
    Cpu() {
        name = "cpu";
        device = "host CPU";
        runtime = "C++20";
    }
    Batch apply(std::span<const Edge> old, bool grow, uint32_t next) override {
        ++dispatches;
        Batch batch;
        if (grow) {
            for (auto edge : old) {
                for (int k = 0; k < 2; ++k) {
                    edge.id = next++;
                    batch.output.push_back(edge);
                }
            }
            return batch;
        }
        auto n = old.size();
        batch.output.assign(old.begin(), old.end());
        batch.marks.resize(n * n);
        Adjacency adjacency;
        for (size_t j = 0; j < n; ++j)
            adjacency.add(old[j].a, j);
        std::vector<bool> claimed(n);
        for (size_t i = 0; i < n; ++i) {
            for (auto j : adjacency.outgoing(old[i].c)) {
                if (!matches(old[i], old[j]))
                    continue;
                if (claimed[i] || claimed[j]) {
                    batch.marks[i * n + j] = rejected;
                    continue;
                }
                batch.marks[i * n + j] = accepted;
                claimed[i] = claimed[j] = true;
                batch.output[i].b = old[j].b;
                batch.output[j].b = old[i].b;
            }
        }
        return batch;
    }
};
} // namespace
std::unique_ptr<Backend> cpu() { return std::make_unique<Cpu>(); }
} // namespace biosphere::hypergraph
