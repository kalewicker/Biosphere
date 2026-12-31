#pragma once
#include "core/api.hpp"
#include <span>
#include <vector>
namespace biosphere::neural {
enum class Activation : uint8_t { linear, tanh };
struct Unit {
    uint32_t id;
    double activity = 0, bias = 0, gain = 1, alpha = 1;
    Activation activation = Activation::linear;
    NLOHMANN_DEFINE_TYPE_INTRUSIVE(Unit, id, activity, bias, gain, alpha, activation)
};
struct Edge {
    uint32_t id, from, to;
    double weight;
    uint32_t delay = 0;
    bool plastic = true;
    double trace = 0;
    NLOHMANN_DEFINE_TYPE_INTRUSIVE(Edge, id, from, to, weight, delay, plastic, trace)
};
struct Rule {
    double eta = .1, low = -2, high = 2;
    NLOHMANN_DEFINE_TYPE_INTRUSIVE(Rule, eta, low, high)
};
struct Edit {
    std::vector<uint32_t> remove_units, remove_edges;
    std::vector<Unit> grow_units;
    std::vector<Edge> grow_edges;
};
class Network;
struct Provider {
    virtual ~Provider() = default;
    virtual void step(Network &, std::span<const double>, std::span<const double>) = 0;
    virtual std::string profile() const = 0;
};
class Network {
    friend struct Device;
    Rule rule;
    std::vector<Unit> nodes;
    std::vector<Edge> links;
    std::vector<uint32_t> offsets, sources;
    std::vector<double> history;
    std::vector<uint64_t> since;
    uint32_t depth = 1;
    uint64_t next_unit = 0, next_edge = 0;
    uint64_t work = 0;
    uint64_t tick = 0, clips = 0;

  public:
    Network(std::vector<Unit> units, std::vector<Edge> edges, Rule rule = {});
    // Empty modulation freezes weights and traces. Ports use ascending unit ID.
    void step(std::span<const double> input, std::span<const double> modulation = {});
    // Explicit structural boundary. Returns the number of cancelled deliveries.
    uint64_t develop(const Edit &edit);
    uint64_t edge_visits() const { return work; }
    const auto &units() const { return nodes; }
    const auto &edges() const { return links; }
    uint64_t saturations() const { return clips; }
    size_t delay_bytes() const { return history.size() * sizeof(double); }
    size_t storage() const;
    std::string snapshot() const;
    static Network restore(const std::string &bytes);
};
} // namespace biosphere::neural
