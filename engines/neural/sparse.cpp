#include "sparse.hpp"
#include <algorithm>
#include <cmath>
#include <map>
#include <set>
namespace biosphere::neural {
namespace {
void require(bool ok) {
    if (!ok)
        throw std::invalid_argument("invalid sparse network, state or update");
}
} // namespace
Network::Network(std::vector<Unit> units, std::vector<Edge> edges, Rule r)
    : rule(r), nodes(std::move(units)), links(std::move(edges)) {
    require(!nodes.empty() && nodes.size() <= 4096 && links.size() <= 65536 &&
            std::isfinite(r.eta) && std::isfinite(r.low) && std::isfinite(r.high) &&
            r.low <= r.high);
    std::sort(nodes.begin(), nodes.end(), [](auto &a, auto &b) { return a.id < b.id; });
    std::sort(links.begin(), links.end(),
              [](auto &a, auto &b) { return std::tie(a.to, a.id) < std::tie(b.to, b.id); });
    std::map<uint32_t, uint32_t> index;
    offsets.resize(nodes.size() + 1);
    for (const auto &u : nodes) {
        next_unit = uint64_t(u.id) + 1;
        require(index.emplace(u.id, index.size()).second && std::isfinite(u.activity) &&
                std::isfinite(u.bias) && std::isfinite(u.gain) && u.alpha >= 0 && u.alpha <= 1 &&
                u.activation <= Activation::tanh);
    }
    std::set<uint32_t> ids;
    for (const auto &e : links) {
        require(ids.insert(e.id).second && index.contains(e.from) && index.contains(e.to) &&
                e.delay <= 63 && e.weight >= r.low && e.weight <= r.high && std::isfinite(e.trace));
        next_edge = std::max(next_edge, uint64_t(e.id) + 1);
        since.push_back(0);
        require(++offsets[index.at(e.to) + 1] <= 4096);
        sources.push_back(index.at(e.from));
        depth = std::max(depth, e.delay + 1);
    }
    for (size_t i = 1; i < offsets.size(); ++i)
        offsets[i] += offsets[i - 1];
    history.resize(nodes.size() * depth);
    for (size_t i = 0; i < nodes.size(); ++i)
        history[i] = nodes[i].activity;
}
void Network::step(std::span<const double> input, std::span<const double> modulation) {
    size_t n = nodes.size();
    require(input.size() == n && (modulation.empty() || modulation.size() == n) &&
            tick < UINT64_MAX);
    require(links.size() <= UINT64_MAX - work);
    auto signal = [&](size_t j) {
        if (tick - since[j] < links[j].delay)
            return 0.;
        auto slot = (tick % depth + depth - links[j].delay) % depth;
        return history[slot * n + sources[j]];
    };
    std::vector<double> next(n);
    for (size_t i = 0; i < n; ++i) {
        const auto &u = nodes[i];
        double drive = u.bias + input[i];
        for (uint32_t j = offsets[i]; j < offsets[i + 1]; ++j)
            drive += links[j].weight * signal(j);
        drive *= u.gain;
        require(std::isfinite(drive));
        double active = u.activation == Activation::linear ? drive : std::tanh(drive);
        next[i] = (1 - u.alpha) * u.activity + u.alpha * active;
        require(std::isfinite(next[i]));
    }
    if (!modulation.empty()) {
        auto updates = links;
        uint64_t count = 0;
        for (size_t i = 0; i < n; ++i) {
            require(std::isfinite(modulation[i]));
            for (uint32_t j = offsets[i]; j < offsets[i + 1]; ++j) {
                auto &e = updates[j];
                if (!e.plastic)
                    continue;
                e.trace = signal(j) * next[i];
                double raw = e.weight + rule.eta * modulation[i] * e.trace;
                require(std::isfinite(raw) && std::isfinite(e.trace));
                e.weight = std::clamp(raw, rule.low, rule.high);
                count += raw != e.weight;
            }
        }
        require(count <= UINT64_MAX - clips);
        clips += count;
        links.swap(updates);
    }
    work += links.size();
    ++tick;
    for (size_t i = 0; i < n; ++i)
        nodes[i].activity = history[(tick % depth) * n + i] = next[i];
}
uint64_t Network::develop(const Edit &edit) {
    std::set<uint32_t> removed(edit.remove_units.begin(), edit.remove_units.end());
    std::set<uint32_t> pruned(edit.remove_edges.begin(), edit.remove_edges.end());
    require(removed.size() == edit.remove_units.size() &&
            pruned.size() == edit.remove_edges.size());
    std::vector<Unit> units;
    std::vector<Edge> edges;
    std::map<uint32_t, size_t> previous;
    std::map<uint32_t, uint64_t> births;
    for (size_t i = 0; i < nodes.size(); ++i) {
        if (removed.erase(nodes[i].id))
            continue;
        previous.emplace(nodes[i].id, i);
        units.push_back(nodes[i]);
    }
    uint64_t dropped = 0;
    for (size_t i = 0; i < links.size(); ++i) {
        auto &edge = links[i];
        if (pruned.erase(edge.id)) {
            dropped += std::min<uint64_t>(edge.delay, tick - since[i]);
            continue;
        }
        births.emplace(edge.id, since[i]);
        edges.push_back(edge);
    }
    require(removed.empty() && pruned.empty() && edit.grow_units.size() <= 4096 - units.size() &&
            edit.grow_edges.size() <= 65536 - edges.size());
    for (auto unit : edit.grow_units) {
        require(unit.id >= next_unit);
        units.push_back(unit);
    }
    for (auto edge : edit.grow_edges) {
        require(edge.id >= next_edge && edge.trace == 0);
        edges.push_back(edge);
        births.emplace(edge.id, tick);
    }
    // Construct all indices off to the side. Dangling endpoints reject the entire edit.
    Network proposal(std::move(units), std::move(edges), rule);
    proposal.next_unit = std::max(next_unit, proposal.next_unit);
    proposal.next_edge = std::max(next_edge, proposal.next_edge);
    proposal.clips = clips;
    proposal.tick = tick;
    proposal.work = work;
    for (size_t j = 0; j < proposal.links.size(); ++j)
        proposal.since[j] = births.at(proposal.links[j].id);
    std::fill(proposal.history.begin(), proposal.history.end(), 0.);
    for (size_t j = 0; j < proposal.nodes.size(); ++j) {
        auto it = previous.find(proposal.nodes[j].id);
        if (it == previous.end()) {
            proposal.history[(tick % proposal.depth) * proposal.nodes.size() + j] =
                proposal.nodes[j].activity;
            continue;
        }
        for (uint32_t age = 0; age < std::min(depth, proposal.depth) && age <= tick; ++age)
            proposal.history[((tick - age) % proposal.depth) * proposal.nodes.size() + j] =
                history[((tick - age) % depth) * nodes.size() + it->second];
    }
    *this = std::move(proposal);
    return dropped;
}
size_t Network::storage() const {
    return sizeof(*this) + nodes.capacity() * sizeof(Unit) + links.capacity() * sizeof(Edge) +
           history.capacity() * sizeof(double) + since.capacity() * sizeof(uint64_t) +
           (offsets.capacity() + sources.capacity()) * sizeof(uint32_t);
}
std::string Network::snapshot() const {
    Json body = {{"version", 1},           {"units", nodes},        {"edges", links},
                 {"rule", rule},           {"history", history},    {"tick", tick},
                 {"clips", clips},         {"since", since},        {"work", work},
                 {"next_unit", next_unit}, {"next_edge", next_edge}};
    return Json{{"body", body}, {"sha256", digest(body.dump())}}.dump();
}
Network Network::restore(const std::string &bytes) {
    require(bytes.size() <= 32 * 1024 * 1024);
    auto b = parse_json(bytes).at("body");
    for (auto key : {"tick", "clips", "next_unit", "next_edge", "work"})
        require(b.at(key).is_number_unsigned());
    for (auto &u : b.at("units"))
        require(u.at("id").is_number_unsigned() && u.at("activation").is_number_unsigned());
    for (auto &e : b.at("edges"))
        for (auto key : {"id", "from", "to", "delay"})
            require(e.at(key).is_number_unsigned());
    for (auto &t : b.at("since"))
        require(t.is_number_unsigned());
    Network net(b.at("units"), b.at("edges"), b.at("rule"));
    net.tick = b.at("tick");
    net.clips = b.at("clips");
    require(b.at("next_unit") >= net.next_unit && b.at("next_edge") >= net.next_edge);
    net.next_unit = b.at("next_unit");
    net.next_edge = b.at("next_edge");
    net.work = b.at("work");
    net.since = b.at("since").get<std::vector<uint64_t>>();
    require(net.since.size() == net.links.size());
    for (auto t : net.since)
        require(t <= net.tick);
    auto past = b.at("history").get<std::vector<double>>();
    require(past.size() == net.history.size());
    for (size_t i = 0; i < past.size(); ++i) {
        auto slot = i / net.nodes.size();
        require(std::isfinite(past[i]) && (slot <= net.tick || past[i] == 0));
        if (slot == net.tick % net.depth)
            require(past[i] == net.nodes[i % net.nodes.size()].activity);
    }
    net.history = std::move(past);
    require(net.snapshot() == bytes);
    return net;
}
} // namespace biosphere::neural
