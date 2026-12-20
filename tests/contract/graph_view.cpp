#include "engines/graph/view.hpp"

int main() {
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
