#pragma once
#include "core/api.hpp"

namespace biosphere::neural {
// Versioned physical circuits are separate from dimensionless sparse v1 requests.
Json circuit(const Json &request, const Json &previous);
} // namespace biosphere::neural
