#pragma once
#include "core/api.hpp"

namespace biosphere::neural {
// Versioned physical circuits are separate from dimensionless sparse v1 requests.
Json cable(const Json &request, const Json &previous);
struct PointProvider;
Json circuit(const Json &request, const Json &previous, PointProvider *provider = nullptr);
} // namespace biosphere::neural
