#pragma once
#include "core/api.hpp"
#include <set>
#include <span>
#include <vector>

namespace biosphere::neural {
// Flattened per-cell drives. Held cells have an empty span.
struct Segment {
    double current;
    uint32_t start_us, duration_us;
};
struct PointParameters {
    double leak, reversal, capacitance, threshold, reset;
    bool spiking;
};
struct Pulse {
    size_t cell;
    uint64_t start, end;
    double current;
};
struct Contact {
    size_t source, target;
    uint64_t delay, tau;
    double amplitude;
};
enum class PlasticRule : uint32_t { fixed, pair, triplet, reward };
enum class PlasticMask : uint32_t { open, freeze, induction, expression, transmission };
struct Reward {
    uint32_t time;
    double value;
};
struct Plasticity {
    PlasticRule rule = PlasticRule::fixed;
    PlasticMask mask = PlasticMask::open;
    double weight = 1, low = 0, high = 1, eta = 0, initial_credit = 0;
    uint32_t tau = 1, slow_tau = 1, credit_tau = 1;
    std::vector<Reward> rewards;
};
struct PlasticState {
    double weight = 1, pre = 0, post = 0, slow = 0, credit = 0;
    uint32_t clips = 0;
};
using Pending = std::set<std::pair<uint64_t, size_t>>;
struct PointBatch {
    PointParameters params;
    uint32_t step, start, until, refractory, chunk;
    bool private_state;
    std::span<const Pulse> pulses;
    std::span<const Contact> contacts;
    std::span<const size_t> observed;
    std::span<double> voltage, currents;
    std::span<uint64_t> held;
    Pending &pending;
    size_t suppress_index;
    uint64_t suppress_us;
    size_t retired;
    std::span<const Plasticity> rules;
    std::span<PlasticState> learning;
};
struct BatchEvent {
    uint32_t time_us, index;
    double crossing_offset_us; // -1 denotes a contact arrival
};
struct BatchSample {
    float voltage, charge;
};
struct BatchResult {
    std::vector<BatchEvent> events;
    std::vector<BatchSample> samples;
    Json placement;
};
struct PointProvider {
    virtual BatchResult batch(PointBatch &state) = 0;
    virtual ~PointProvider() = default;
    virtual void advance(const PointParameters &, std::span<const uint32_t> offsets,
                         std::span<const Segment> segments, std::span<double> voltage,
                         std::span<double> crossing_us) = 0;
    virtual Json placement() const = 0;
};
} // namespace biosphere::neural
