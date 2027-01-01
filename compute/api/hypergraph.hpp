#pragma once
#include "compute/api/meter.hpp"
#include <cstdint>
#include <memory>
#include <span>
#include <string>
#include <vector>
namespace biosphere::hypergraph {
struct Edge {
    uint32_t id, a, b, c;
};
static_assert(sizeof(Edge) == 16);
using Edges = std::vector<Edge>;
enum Mark : uint32_t { absent, pending, accepted, rejected, winner };
struct Batch {
    Edges output;
    std::vector<uint32_t> marks;
    uint32_t rounds = 0;
};
struct SparseBatch : Batch {
    // Two row indices per join, in lexicographic order. A failed predicate marks it absent.
    std::vector<uint32_t> pairs;
    uint64_t peak_bytes = 0;
};
struct Backend {
    Meter meter;
    std::string name, device, runtime;
    uint32_t dispatches = 0, group_width = 1;
    virtual ~Backend() = default;
    virtual unsigned configure_cpu(unsigned) { return 0; }
    // Input is sorted by stable edge ID. Rank i*n+j orders directed matches.
    virtual SparseBatch sparse(std::span<const Edge> input) = 0;
    virtual Batch apply(std::span<const Edge> input, bool grow, uint32_t next_id) = 0;
};
using Factory = std::unique_ptr<Backend>();
Factory cpu, accelerator;
} // namespace biosphere::hypergraph
