#pragma once
#include <cstddef>
#include <cstdint>
#include <map>
#include <span>
#include <vector>

namespace biosphere {
// Preserve the caller's edge ordering within each source bucket.
class Adjacency {
    std::map<uint32_t, std::vector<size_t>> rows;

  public:
    void add(uint32_t source, size_t index) { rows[source].push_back(index); }
    std::span<const size_t> outgoing(uint32_t source) const {
        auto it = rows.find(source);
        if (it == rows.end())
            return {};
        return it->second;
    }
};
} // namespace biosphere
