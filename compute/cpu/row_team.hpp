#pragma once
#include <condition_variable>
#include <mutex>
#include <cstdint>
#include <stdexcept>
#include <thread>
#include <type_traits>
#include <vector>

namespace biosphere {
// One synchronous caller owns the grid. Workers read the old buffer and
// write disjoint complete rows. Neither buffer can swap until all lanes finish.
class RowTeam {
    unsigned height, width;
    std::mutex mutex;
    std::condition_variable start, finished;
    uint64_t generation = 0;
    unsigned pending = 0;
    bool stopping = false;
    std::vector<std::thread> workers;
    using Task = void (*)(const void *, unsigned, unsigned, unsigned) noexcept;
    Task task = nullptr;
    const void *context = nullptr;

    void run(unsigned lane) const noexcept {
        const auto begin = [this](unsigned i) { return uint64_t(height) * i / width; };
        task(context, lane, begin(lane), begin(lane + 1));
    }
    void stop() {
        {
            std::lock_guard lock(mutex);
            stopping = true;
        }
        start.notify_all();
        for (auto &worker : workers)
            worker.join();
    }
    static unsigned checked(unsigned rows, unsigned count) {
        if (count < 2 || count > 32 || count > rows)
            throw std::invalid_argument("invalid CPU row team size");
        return count;
    }

  public:
    RowTeam(unsigned rows, unsigned count) : height(rows), width(checked(rows, count)) {
        workers.reserve(width - 1);
        try {
            for (unsigned i = 1; i < width; ++i)
                workers.emplace_back([this, i] {
                    uint64_t seen = 0;
                    std::unique_lock lock(mutex);
                    for (;;) {
                        start.wait(lock, [&] { return stopping || generation != seen; });
                        if (stopping)
                            return;
                        seen = generation;
                        lock.unlock();
                        run(i);
                        lock.lock();
                        if (--pending == 0)
                            finished.notify_one();
                    }
                });
        } catch (...) {
            stop();
            throw;
        }
    }
    ~RowTeam() { stop(); }
    unsigned size() const { return width; }

    // Dynamic batches (e.g. growing frontiers) may have fewer rows than lanes.
    template <class F> void dispatch(unsigned rows, const F &fn) {
        height = rows;
        dispatch(fn);
    }

    template <class F> void dispatch(const F &fn) {
        static_assert(std::is_nothrow_invocable_v<const F &, unsigned, unsigned, unsigned>);
        // Park helpers between dispatches even if the host has fewer cores
        // than lanes. The generation predicate covers late starts and wakeups.
        std::unique_lock lock(mutex);
        context = &fn;
        task = [](const void *p, unsigned lane, unsigned start, unsigned end) noexcept {
            (*static_cast<const F *>(p))(lane, start, end);
        };
        pending = width - 1;
        ++generation;
        lock.unlock();
        start.notify_all();
        run(0);
        lock.lock();
        finished.wait(lock, [&] { return pending == 0; });
        context = nullptr;
    }
};
} // namespace biosphere
