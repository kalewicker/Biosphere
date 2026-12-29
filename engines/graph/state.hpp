#pragma once
#include "engines/graph/view.hpp"
#include <algorithm>
#include <cmath>
#include <optional>
#include <tuple>

namespace biosphere::graph {
struct Link {
    Arc arc;
    uint32_t type = 0;
    double payload = 0;
    std::optional<double> weight = std::nullopt;
};

// Immutable CPU generation. Logical vertex IDs index compact, sorted rows.
class State {
    std::map<uint32_t, size_t> row;
    std::vector<size_t> offsets;
    std::vector<Link> links;
    std::set<uint32_t> retired;

    void rebuild() {
        std::set<uint32_t> seen;
        offsets.assign(row.size() + 1, 0);
        for (const auto &link : links) {
            auto [id, source, target] = link.arc;
            if (!row.contains(source) || !row.contains(target) || !seen.insert(id).second ||
                retired.contains(id) || !std::isfinite(link.payload) ||
                !std::isfinite(link.weight.value_or(1)))
                throw std::invalid_argument("invalid graph link");
            ++offsets[row.at(source) + 1];
        }
        for (size_t i = 1; i < offsets.size(); ++i)
            offsets[i] += offsets[i - 1];
        auto key = [](Arc a) { return std::tuple{a.source, a.target, a.id}; };
        std::sort(links.begin(), links.end(),
                  [&](const Link &a, const Link &b) { return key(a.arc) < key(b.arc); });
    }

  public:
    State(std::span<const uint32_t> vertices, std::vector<Link> edges)
        : links(std::move(edges)) {
        for (auto id : vertices)
            if (!row.emplace(id, 0).second)
                throw std::invalid_argument("duplicate vertex");
        size_t i = 0;
        for (auto &entry : row)
            entry.second = i++;
        rebuild();
    }

    std::span<const Link> outgoing(uint32_t vertex) const {
        auto i = row.at(vertex);
        return std::span<const Link>(links).subspan(offsets[i], offsets[i + 1] - offsets[i]);
    }

    // Read only this generation. Each destination sees sources then link IDs in
    // ascending order. Return its accumulated messages with the next generation.
    template <class T, class Reduce>
    auto step(T zero, Reduce reduce, std::span<const uint32_t> remove = {},
              std::span<const Link> insert = {}) const {
        std::map<uint32_t, T> values;
        for (const auto &entry : row)
            values.emplace(entry.first, zero);
        for (const auto &link : links) {
            auto &value = values.at(link.arc.target);
            value = reduce(value, link);
        }
        State next = *this;
        for (auto id : remove)
            if (!next.retired.insert(id).second)
                throw std::invalid_argument("repeated tombstone");
        auto count = std::erase_if(next.links, [&](const Link &link) {
            return next.retired.contains(link.arc.id);
        });
        if (count != remove.size())
            throw std::invalid_argument("unknown tombstone");
        next.links.insert(next.links.end(), insert.begin(), insert.end());
        next.rebuild();
        return std::pair{std::move(values), std::move(next)};
    }
};
} // namespace biosphere::graph
