#pragma once
#include "core/cpu_threads.hpp"
#include <chrono>
#include <iostream>

namespace biosphere {
struct Probe {
    using Clock = std::chrono::steady_clock;
    Clock::time_point start = Clock::now();
    unsigned cpu_threads = 0;
    int report(const std::string &backend, const std::string &device, const Json &operations,
               bool device_validation = false) {
        auto elapsed = std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start);
        Json result = {{"backend", backend}, {"device", device}, {"operations", operations},
                          {"probe_ns", elapsed.count()}};
        if (device_validation)
            result["validation"] = "metal.first_invalid_word.v1";
        if (cpu_threads)
            result["cpu_threads"] = cpu_threads;
        std::cout << result.dump() << '\n';
        return 0;
    }
};
} // namespace biosphere
