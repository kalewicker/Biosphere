#pragma once
#include "compute/api/hypergraph.hpp"
#include <algorithm>
#include <array>
#include <numeric>
#include <stdexcept>

namespace biosphere::hypergraph {
// Sort by (source, row) so each source bucket preserves stable edge order.
// Count first. A hub can otherwise exhaust memory before any claim is made.
template <class Dispatch>
SparseBatch join_rows(std::span<const Edge> input, Dispatch dispatch) {
    if (input.empty() || input.size() > 1000000)
        throw std::length_error("sparse edge limit");
    const uint32_t n = input.size();
    std::vector<uint32_t> order(n);
    std::iota(order.begin(), order.end(), 0u);
    for (uint32_t i = 1; i < n; ++i)
        if (input[i - 1].id >= input[i].id)
            throw std::invalid_argument("unordered edge IDs");
    std::sort(order.begin(), order.end(), [&](auto a, auto b) {
        return input[a].a != input[b].a ? input[a].a < input[b].a : a < b;
    });
    SparseBatch result;
    // Each lane owns a contiguous range of left rows on both passes.
    // Prefix sums assign disjoint output slots in rank order without atomics.
    std::array<uint64_t, 32> offsets{};
    for (unsigned pass = 0; pass < 2; ++pass) {
        dispatch(n, [&](unsigned lane, unsigned begin, unsigned end) noexcept {
            uint64_t k = offsets[lane];
            for (uint32_t i = begin; i < end; ++i) {
                auto node = input[i].c;
                auto first = std::lower_bound(order.begin(), order.end(), node,
                                               [&](auto j, auto value) { return input[j].a < value; });
                auto last = std::upper_bound(first, order.end(), node,
                                              [&](auto value, auto j) { return value < input[j].a; });
                if (!pass) {
                    k += last - first;
                    if (k > 8000000)
                        break;
                } else
                    for (auto it = first; it != last; ++it) {
                        result.pairs[2 * k] = i;
                        result.pairs[2 * k + 1] = *it;
                        ++k;
                    }
            }
            offsets[lane] = k;
        });
        if (!pass) {
            uint64_t total = 0;
            for (auto &count : offsets) {
                auto start = total;
                total += count;
                count = start;
            }
            if (total > 8000000)
                throw std::length_error("sparse join limit");
            result.pairs.resize(2 * total);
        }
    }
    result.peak_bytes = 4ULL * (order.size() + result.pairs.size());
    return result;
}

inline SparseBatch join(std::span<const Edge> input) {
    return join_rows(input, [](unsigned n, auto visit) { visit(0, 0, n); });
}

// Packed device words: input, output, pairs, marks, preferred pair per edge,
// CSR offsets and incident pair indices. All offsets fit uint32 at join limits.
inline std::vector<uint32_t> pack(std::span<const Edge> input, SparseBatch &batch) {
    const uint32_t n = input.size(), m = batch.pairs.size() / 2;
    std::vector<uint32_t> data(10 * n + 5 * m + 1);
    for (uint32_t i = 0; i < n; ++i) {
        auto e = input[i];
        data[4 * i] = e.id;
        data[4 * i + 1] = e.a;
        data[4 * i + 2] = e.b;
        data[4 * i + 3] = e.c;
    }
    std::copy(batch.pairs.begin(), batch.pairs.end(), data.begin() + 8 * n);
    auto offsets = data.data() + 9 * n + 3 * m;
    auto incident = offsets + n + 1;
    for (auto i : batch.pairs)
        ++offsets[i + 1];
    std::partial_sum(offsets, offsets + n + 1, offsets);
    // Reuse the preference array for fill cursors.
    auto cursors = offsets - n;
    std::copy_n(offsets, n, cursors);
    for (uint32_t k = 0; k < 2 * m; ++k)
        incident[cursors[batch.pairs[k]]++] = k / 2;
    return data;
}

template <class Launch>
SparseBatch resolve(SparseBatch batch, uint32_t n, size_t device_bytes, Launch launch) {
    const uint32_t m = batch.pairs.size() / 2;
    batch.output.resize(n);
    batch.marks.resize(m);
    // Host upload vector remains live through synchronous readback.
    batch.peak_bytes = 2 * device_bytes + 4ULL * (3 * m + 4 * n);
    if (m) {
        launch(5, m, 0, nullptr, 0);
        do {
            if (++batch.rounds > std::min(n, 4096u))
                throw std::runtime_error("sparse round limit");
            launch(6, n, 0, nullptr, 0);
            launch(7, m, 8 * n + 2 * m, batch.marks.data(), m * sizeof(uint32_t));
        } while (std::find(batch.marks.begin(), batch.marks.end(), pending) != batch.marks.end());
    }
    launch(8, n, 4 * n, batch.output.data(), n * sizeof(Edge));
    return batch;
}
} // namespace biosphere::hypergraph
