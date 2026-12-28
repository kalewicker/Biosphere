#pragma once
#include "compute/api/hypergraph.hpp"
#include "compute/common/sparse.hpp"
#include <algorithm>
#include <stdexcept>
namespace biosphere::hypergraph {
static_assert(absent == 0 && pending == 1 && accepted == 2 && rejected == 3 && winner == 4);
inline size_t scratch_bytes(size_t n, bool grow) {
    if (n > 4096)
        throw std::length_error("dense rewrite limit");
    return sizeof(uint32_t) * (12 * n + (grow ? 0 : 2 * n * n));
}
template <class Launch> Batch dispatch(unsigned n, bool grow, Launch launch) {
    (void)scratch_bytes(n, grow);
    Batch batch;
    batch.output.resize(grow ? 2 * n : n);
    if (!grow) {
        batch.marks.resize(n * n);
        launch(0, n * n, 0, nullptr, 0);
        do {
            if (++batch.rounds > n)
                throw std::runtime_error("rewrite claims failed to converge");
            launch(1, n * n, 0, nullptr, 0);
            launch(2, n * n, 12 * n, batch.marks.data(), n * n * sizeof(uint32_t));
        } while (std::find(batch.marks.begin(), batch.marks.end(), pending) != batch.marks.end());
    }
    launch(grow ? 4 : 3, batch.output.size(), 4 * n, batch.output.data(),
           batch.output.size() * sizeof(Edge));
    return batch;
}
} // namespace biosphere::hypergraph
