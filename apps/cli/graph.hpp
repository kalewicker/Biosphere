#pragma once
#include "compute/api/graph.hpp"
#include "core/api.hpp"
#include "engines/graph/state.hpp"

namespace biosphere::graph {
struct Reduction {
    uint32_t count = 0, ordered = 0;
    void add(uint32_t id) { ordered += ++count * id; }
};

inline Json reduce(const Json &request, void (*dispatch)(Segments &) = nullptr) {
    auto check = [](bool ok) {
        if (!ok)
            throw std::invalid_argument("invalid graph request");
    };
    auto number = [&](const Json &n) {
        check(n.is_number_unsigned() && n <= UINT32_MAX);
        return n.get<uint32_t>();
    };
    check(request.size() == 2 && request.at("kind") == "graph");
    const auto &initial = request.at("initial");
    const auto &vertices = initial.at("vertices"), &links = initial.at("links");
    check(initial.size() == 2 && vertices.is_array() && !vertices.empty() &&
          vertices.size() <= 4096 && links.is_array() && links.size() <= 65536);
    std::vector<uint32_t> ids;
    std::vector<Link> edges;
    for (const auto &id : vertices)
        ids.push_back(number(id));
    for (const auto &link : links) {
        check(link.is_array() && link.size() == 3);
        edges.push_back({{number(link[0]), number(link[1]), number(link[2])}});
    }
    State state(ids, std::move(edges));
    std::sort(ids.begin(), ids.end());
    Json rows = Json::array(), order = Json::array();
    auto emit = [&](uint32_t id, Reduction in, Reduction out) {
        rows.push_back({{"id", id}, {"incoming", in.count}, {"outgoing", out.count}});
        order.push_back({{"id", id}, {"incoming", in.ordered}, {"outgoing", out.ordered}});
    };
    Json placement = {{"backend", "cpu"}};
    if (!dispatch) {
        auto incoming = state.step(Reduction{}, [](Reduction value, const Link &edge) {
            value.add(edge.arc.id);
            return value;
        }).first;
        for (auto id : ids) {
            Reduction out;
            for (const auto &link : state.outgoing(id))
                out.add(link.arc.id);
            emit(id, incoming.at(id), out);
        }
    } else {
        // State owns validation and stable adjacency. Bucket by destination
        // while traversing sources in order, without indexing by logical ID.
        std::map<uint32_t, std::vector<uint32_t>> inbox;
        for (auto id : ids)
            for (const auto &link : state.outgoing(id))
                inbox[link.arc.target].push_back(link.arc.id);
        Segments s{};
        s.count = 2 * ids.size();
        s.input.resize(s.count + 1);
        s.input.reserve(s.count + 1 + 2 * links.size());
        s.output.resize(2 * s.count);
        uint32_t k = 0;
        for (auto id : ids) {
            const auto &in = inbox[id];
            s.input.insert(s.input.end(), in.begin(), in.end());
            s.input[++k] = s.input.size() - s.count - 1;
            for (const auto &link : state.outgoing(id))
                s.input.push_back(link.arc.id);
            s.input[++k] = s.input.size() - s.count - 1;
        }
        dispatch(s);
        auto bytes = s.input.size() * sizeof(uint32_t), result = s.output.size() * sizeof(uint32_t);
        placement = {{"backend", s.backend}, {"device", s.device}, {"runtime", s.runtime},
                     {"operation", "graph.ordered_degrees.v1"}, {"dispatches", 1},
                     {"group_width", s.width}, {"segments", s.count}, {"input_bytes", bytes},
                     {"output_bytes", result}, {"device_buffer_bytes", bytes + result}};
        for (size_t i = 0; i < ids.size(); ++i) {
            const auto *p = &s.output[4 * i];
            emit(ids[i], {p[0], p[1]}, {p[2], p[3]});
        }
    }
    return {{"kind", "graph"}, {"rows", rows}, {"link_visits", links.size()},
            {"ordered_id_sums", order}, {"placement", placement}};
}
} // namespace biosphere::graph
