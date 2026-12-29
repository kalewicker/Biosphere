#pragma once
#include <algorithm>
#include <chrono>
#include <cstdint>

namespace biosphere {
// Per worker. Timings are diagnostic only and never enter a state or evidence digest.
struct Meter {
    using Clock = std::chrono::steady_clock;
    Clock::time_point started = Clock::now();
    uint64_t observer_ns = 0, gpu_ns = 0, commands = 0, untimed = 0;
    uint64_t device_peak_bytes = 0, uploaded_bytes = 0, downloaded_bytes = 0;
    uint64_t attempted = 0, accepted = 0, committed = 0, steps = 0;
    void commit(uint64_t updates) {
        accepted += updates;
        ++steps;
    }
    static uint64_t since(Clock::time_point t) {
        return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - t).count();
    }
    void command(double start, double end) {
        ++commands;
        if (start > 0 && end >= start)
            gpu_ns += static_cast<uint64_t>((end - start) * 1e9 + .5);
        else
            ++untimed;
    }
    template <class Sample> void observe(Sample sample) {
        auto before = Clock::now();
        sample();
        observer_ns += since(before);
    }
};
} // namespace biosphere
