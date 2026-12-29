#include "engines/graph/state.hpp"
#include <array>

static bool dynamics(std::array<uint32_t, 3> ids, bool reverse) {
    using namespace biosphere::graph;
    auto [a, b, c] = ids;
    std::vector<Link> edges = {{{2, a, b}, 1, 4, 0.5}, {{1, a, b}, 1, 1},
                               {{3, b, b}, 2, 3}, {{4, b, c}, 2, 4}};
    if (reverse) {
        std::reverse(edges.begin(), edges.end());
        std::reverse(ids.begin(), ids.end());
    }
    State graph(ids, edges);
    auto neighbors = [](const State &g, uint32_t id) {
        std::multiset<uint32_t> result;
        for (const auto &link : g.outgoing(id))
            result.insert(link.arc.target);
        return result;
    };
    if (neighbors(graph, a) != std::multiset{b, b} ||
        neighbors(graph, b) != std::multiset{b, c} || !neighbors(graph, c).empty())
        return false;
    auto degree = [](int n, const Link &) { return n + 1; };
    auto counts = graph.step(0, degree).first;
    if (counts.at(a) != 0 || counts.at(b) != 3 || counts.at(c) != 1)
        return false;
    uint32_t remove[] = {2};
    Link add[] = {{{5, c, a}}};
    auto [values, next] = graph.step(0.0, [](double v, const Link &l) {
        return 10 * v + l.payload * l.weight.value_or(1);
    }, remove, add);
    if (values.at(b) != (a < b ? 123 : 312) || values.at(a) != 0 || values.at(c) != 4 ||
        graph.outgoing(a).size() != 2 || next.outgoing(a).size() != 1 ||
        next.outgoing(a).front().arc.id != 1 || next.outgoing(a).front().type != 1 ||
        next.step(0, degree).first.at(a) != 1)
        return false;
    for (Link invalid : {Link{{2, a, b}}, Link{{1, a, b}}, Link{{6, a, 999}}}) {
        try {
            next.step(0, degree, {}, std::span{&invalid, 1});
            return false;
        } catch (const std::invalid_argument &) {
        }
    }
    return true;
}

int main() {
    if (!dynamics({8, 9, 10}, false) || !dynamics({8, 9, 10}, true) ||
        !dynamics({91, 3, 67}, true))
        return 1;
    using namespace biosphere;
    static_assert(graph::View::schema.arity == 2 && graph::ordered.arity == 3);
    graph::Arc arcs[] = {{1, 8, 9}, {2, 8, 9}, {3, 9, 8}};
    graph::View direct(arcs);
    if (direct.outgoing(8).size() != 2 || !direct.outgoing(7).empty())
        return 1;
    hypergraph::Edge triples[] = {{4, 8, 7, 9}, {5, 8, 6, 9}};
    try {
        graph::View implicit(triples);
        return 1;
    } catch (const std::invalid_argument &) {
    }
    graph::View projected(triples, graph::Projection::first_to_last);
    auto indices = projected.outgoing(8);
    return indices.size() == 2 && projected.at(indices[0]).target == 9 &&
                   projected.at(indices[1]).id == 5
               ? 0
               : 1;
}
