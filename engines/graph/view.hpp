#pragma once
#include "compute/api/adjacency.hpp"
#include "compute/api/hypergraph.hpp"
#include <set>
#include <stdexcept>
#include <string_view>

namespace biosphere::graph {
struct Arc {
    uint32_t id, source, target;
};
struct Schema {
    std::string_view name;
    unsigned arity;
};
inline constexpr Schema directed{"biosphere.graph.directed.v1", 2};
inline constexpr Schema ordered{"biosphere.hypergraph.ordered.v1", 3};
enum class Projection { none, first_to_last };

class View {
    std::vector<Arc> arcs;
    Adjacency index;
    void build() {
        std::set<uint32_t> ids;
        for (size_t i = 0; i < arcs.size(); ++i) {
            if (!ids.insert(arcs[i].id).second)
                throw std::invalid_argument("duplicate arc ID");
            index.add(arcs[i].source, i);
        }
    }

  public:
    static constexpr Schema schema = directed;
    explicit View(std::span<const Arc> input) : arcs(input.begin(), input.end()) { build(); }
    explicit View(std::span<const hypergraph::Edge> input,
                  Projection projection = Projection::none) {
        if (projection != Projection::first_to_last)
            throw std::invalid_argument("ordered triples require an explicit graph projection");
        for (auto e : input)
            arcs.push_back({e.id, e.a, e.c});
        build();
    }
    std::span<const size_t> outgoing(uint32_t source) const { return index.outgoing(source); }
    const Arc &at(size_t i) const { return arcs.at(i); }
};
} // namespace biosphere::graph
