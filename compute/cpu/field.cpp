#include <stdexcept>
#include "compute/api/field.hpp"
#include "compute/cpu/trace.hpp"
#include <vector>
namespace biosphere::field {
namespace {
#include "compute/common/gray_scott.h"
class Cpu final : public Backend {
    Grid grid;
    std::vector<Cell> current, next;

  public:
    Cpu(Grid g, std::span<const Cell> initial)
        : grid(g), current(initial.begin(), initial.end()), next(initial.size()) {
#ifdef BIOSPHERE_TRACE
        for (auto cell : current)
            trace::record("init", trace::bits(cell.u), trace::bits(cell.v));
#endif
        name = "cpu";
        device = "host CPU";
        runtime = "C++20";
    }
    void replace(std::span<const Cell> cells) override {
        if (cells.size() != grid.size())
            throw std::invalid_argument("field exchange shape mismatch");
        current.assign(cells.begin(), cells.end());
    }
    std::span<const Cell> step() override {
        for (uint32_t i = 0; i < grid.size(); ++i) {
            next[i] = update_field(current.data(), i, grid.width, grid.height, grid.rates);
#ifdef BIOSPHERE_TRACE
            trace::record("field", i, trace::bits(next[i].u), trace::bits(next[i].v));
#endif
        }
        current.swap(next);
        ++completed;
        return current;
    }
};
} // namespace
std::unique_ptr<Backend> cpu(Grid g, std::span<const Cell> cells) {
    return std::make_unique<Cpu>(g, cells);
}
} // namespace biosphere::field
