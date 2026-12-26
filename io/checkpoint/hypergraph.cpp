#include "engines/hypergraph/hypergraph.hpp"
#include <algorithm>
#include <set>
namespace biosphere::hypergraph {
void split_births(State &s) {
    std::vector<std::string> children;
    children.reserve(2 * s.births.size());
    for (const auto &parent : s.births) {
        // double_live consumes its immutable input once (version 0, repeat 0).
        auto event = digest(Json::array({"double_live.v1", parent, 0, 0}).dump());
        for (int slot : {0, 1})
            children.push_back(digest(Json::array({"birth.v2", event, slot}).dump()).substr(0, 32));
    }
    if (std::set<std::string>(children.begin(), children.end()).size() != children.size())
        throw std::runtime_error("duplicate H2 birth");
    s.births.swap(children);
}
State initial(const Json &model) {
    State s;
    s.grow = model.at("parameters").at("rule") == "double_live";
    for (auto &item : model.at("initial").at("edges")) {
        const auto &nodes = item.at("nodes");
        if (s.grow)
            s.births.push_back(digest(Json::array({"hypergraph.ordered.v1", "initial", 0, nodes})
                                          .dump()).substr(0, 32));
        s.edges.push_back({item.at("id"), nodes.at(0), nodes.at(1), nodes.at(2)});
    }
    std::sort(s.edges.begin(), s.edges.end(), [](auto x, auto y) { return x.id < y.id; });
    if (!s.edges.empty())
        s.next_id = s.edges.back().id + 1;
    return s;
}
std::string snapshot(const State &s) {
    std::string bytes = "BSHGRF01";
    auto add = [&](uint32_t n) {
        for (int i = 0; i < 4; ++i) {
            bytes.push_back(static_cast<char>(n & 255));
            n >>= 8;
        }
    };
    add(s.grow);
    add(s.batch);
    add(s.next_id);
    add(s.rewrites);
    add(s.edges.size());
    for (auto e : s.edges) {
        add(e.id);
        add(e.a);
        add(e.b);
        add(e.c);
    }
    return bytes;
}
State decode(const Json &model, uint32_t batch, const std::string &bytes) {
    auto invalid = []() { throw std::runtime_error("invalid hypergraph checkpoint"); };
    if (!bytes.starts_with("BSHGRF01") || bytes.size() < 28)
        invalid();
    size_t pos = 8;
    auto word = [&]() {
        uint32_t value = 0;
        for (unsigned i = 0; i < 32; i += 8)
            value |= uint32_t(static_cast<unsigned char>(bytes.at(pos++))) << i;
        return value;
    };
    auto base = initial(model);
    if (word() != base.grow || word() != batch)
        invalid();
    State s;
    s.batch = batch;
    s.grow = base.grow;
    s.next_id = word();
    s.rewrites = word();
    const auto n = word();
    if (n > model.at("parameters").at("edge_cap").get<uint32_t>() || bytes.size() != 28 + 16ull * n)
        invalid();
    if (s.grow) {
        if (batch > 12 || n != (1u << batch) || s.rewrites != n - 1 ||
            uint64_t(base.next_id) + 2ull * (n - 1) != s.next_id)
            invalid();
    } else if (n != base.edges.size() || s.next_id != base.next_id || s.rewrites < batch ||
               s.rewrites > batch * (n / 2))
        invalid();
    for (uint32_t i = 0; i < n; ++i) {
        Edge e{word(), word(), word(), word()};
        const auto original = base.edges.at(s.grow ? 0 : i);
        auto id = s.grow ? s.next_id - n + i : original.id;
        if (e.id != id || e.a != original.a || e.c != original.c || (s.grow && e.b != original.b))
            invalid();
        s.edges.push_back(e);
    }
    if (s.grow) {
        s.births = std::move(base.births);
        for (uint32_t i = 0; i < batch; ++i)
            split_births(s);
    }
    return s;
}
} // namespace biosphere::hypergraph
