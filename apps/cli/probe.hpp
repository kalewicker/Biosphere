#pragma once
#include "core/api.hpp"
#include <chrono>
#include <iostream>

namespace biosphere {
struct Probe {
    using Clock = std::chrono::steady_clock;
    Clock::time_point start = Clock::now();
    int report(const std::string &backend, const std::string &device, const Json &operations) {
        auto elapsed = std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start);
        std::cout << Json{{"backend", backend}, {"device", device}, {"operations", operations},
                          {"probe_ns", elapsed.count()}}.dump() << '\n';
        return 0;
    }
};
} // namespace biosphere
