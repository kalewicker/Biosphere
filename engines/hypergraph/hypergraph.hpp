#pragma once
#include "compute/api/hypergraph.hpp"
#include "core/api.hpp"
#include "io/checkpoint/publication.hpp"
namespace biosphere::hypergraph {
struct State {
    Edges edges;
    uint32_t batch = 0, next_id = 0, rewrites = 0;
    bool grow = false;
};
State initial(const Json &model);
std::string snapshot(const State &state);
State decode(const Json &model, uint32_t batch, const std::string &bytes);
void worker(const fs::path &input, const fs::path &output, Factory &factory,
            checkpoint::Hook hook = nullptr);
void summarize(const fs::path &root, Json &summary);
} // namespace biosphere::hypergraph
