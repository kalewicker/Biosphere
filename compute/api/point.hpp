#pragma once
#include "core/api.hpp"
#include <span>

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
struct PointProvider {
    virtual ~PointProvider() = default;
    virtual void advance(const PointParameters &, std::span<const uint32_t> offsets,
                         std::span<const Segment> segments, std::span<double> voltage,
                         std::span<double> crossing_us) = 0;
    virtual Json placement() const = 0;
};
} // namespace biosphere::neural
