#pragma once
#include "core/api.hpp"

namespace biosphere {
// The worker protocol is also used directly, outside the recipe compiler.
template <class Backend>
unsigned configure_grid_threads(Backend &worker, const Json &count, unsigned height) {
    if (!count.is_number_integer() || count < 1 || count > 32 || count > height)
        throw std::invalid_argument("invalid cpu_threads");
    auto actual = worker.configure_cpu(count.get<unsigned>());
    if (actual != count)
        throw std::runtime_error("requested CPU thread count unavailable");
    return actual;
}
} // namespace biosphere
