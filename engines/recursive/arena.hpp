#pragma once
#include "core/api.hpp"
#include <array>
#include <cstdint>
#include <vector>
#include <span>

namespace biosphere::recursive {
struct Handle {
    uint32_t slot, generation;
    bool operator==(const Handle &) const = default;
};
struct Node {
    uint32_t generation, count;
    std::array<Handle, 3> links;
    bool operator==(const Node &) const = default;
};
static_assert(sizeof(Node) == 32);
struct Limits {
    uint32_t nodes, frontier;
    uint64_t workspace, checkpoint;
};
struct Forecast {
    uint64_t nodes, frontier, workspace, checkpoint;
    std::string reason;
};
struct Provider {
    static constexpr uint32_t window = 16384;
    virtual ~Provider() = default;
    virtual void grow(std::vector<Node> &, uint32_t start, uint32_t end, uint32_t budget) = 0;
    virtual void gather(std::span<Node>) = 0;
    virtual Json placement() const = 0;
};
class Arena {
    // Append-only cohorts. Generation zero contains the three seed nodes.
    uint32_t depth = 0;
    std::vector<Node> rows;
    void expand();
    void validate() const;
    explicit Arena(std::vector<Node> seed) : rows(std::move(seed)) {}

  public:
    Arena();
    uint32_t generation() const { return depth; }
    uint32_t frontier() const { return 1u << depth; }
    uint64_t live_bytes() const { return rows.size() * sizeof(Node); }
    const Node &at(Handle ref) const;
    Forecast forecast(const Limits &limit) const;
    void grow(Provider &, uint32_t end, uint32_t budget, const Limits &);
    bool advance(const Limits &limit);
    Json traverse(uint32_t budget, bool unique, uint32_t unfold_depth = 0, Provider *provider = nullptr) const;
    std::string snapshot() const;
    static Arena restore(const std::string &bytes, const Limits &limit);
};
Json run(const Json &plan, const fs::path &root, const fs::path &parent, Provider *provider = nullptr);
} // namespace biosphere::recursive
