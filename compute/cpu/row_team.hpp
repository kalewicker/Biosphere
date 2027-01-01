#pragma once
#include <barrier>
#include <cstdint>
#include <stdexcept>
#include <thread>
#include <type_traits>
#include <vector>

namespace biosphere {
// One synchronous caller owns the grid. Workers read the old buffer and
// write disjoint complete rows. Neither buffer can swap before the second fence.
class RowTeam {
    unsigned height, width;
    std::barrier<> fence;
    std::vector<std::thread> workers;
    using Task = void (*)(const void *, unsigned, unsigned, unsigned) noexcept;
    Task task = nullptr;
    const void *context = nullptr;

    void run(unsigned lane) const noexcept {
        const auto begin = [this](unsigned i) { return uint64_t(height) * i / width; };
        task(context, lane, begin(lane), begin(lane + 1));
    }
    void stop() {
        task = nullptr;
        // Construction may have failed before all participants were started.
        for (size_t i = workers.size() + 1; i < width; ++i)
            fence.arrive_and_drop();
        fence.arrive_and_wait();
        for (auto &worker : workers)
            worker.join();
    }
    static unsigned checked(unsigned rows, unsigned count) {
        if (count < 2 || count > 32 || count > rows)
            throw std::invalid_argument("invalid CPU row team size");
        return count;
    }

  public:
    RowTeam(unsigned rows, unsigned count) : height(rows), width(checked(rows, count)), fence(width) {
        workers.reserve(width - 1);
        try {
            for (unsigned i = 1; i < width; ++i)
                workers.emplace_back([this, i] {
                    for (;;) {
                        fence.arrive_and_wait();
                        if (!task)
                            return;
                        run(i);
                        fence.arrive_and_wait();
                    }
                });
        } catch (...) {
            stop();
            throw;
        }
    }
    ~RowTeam() { stop(); }
    unsigned size() const { return width; }

    template <class F> void dispatch(const F &fn) {
        static_assert(std::is_nothrow_invocable_v<const F &, unsigned, unsigned, unsigned>);
        context = &fn;
        task = [](const void *p, unsigned lane, unsigned start, unsigned end) noexcept {
            (*static_cast<const F *>(p))(lane, start, end);
        };
        fence.arrive_and_wait();
        run(0);
        fence.arrive_and_wait();
        context = nullptr;
    }
};
} // namespace biosphere
