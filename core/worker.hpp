#pragma once
#include <atomic>
#include <memory>
#include <thread>
#include <type_traits>
#include <utility>

namespace biosphere {
// Some Apple libc++ installations lack the C++20 stop-token library.
// The benchmark workers only need polling and joining at scope exit.
class Worker {
    std::shared_ptr<std::atomic<bool>> stopped;
    std::thread thread;

  public:
    struct Token {
        std::shared_ptr<std::atomic<bool>> flag;
        bool stop_requested() const { return flag->load(); }
    };

    template <class F> explicit Worker(F f)
        : stopped(std::make_shared<std::atomic<bool>>(false)),
          thread([token = Token{stopped}, task = std::move(f)]() mutable {
              if constexpr (std::is_invocable_v<F, Token>)
                  task(token);
              else
                  task();
          }) {}
    Worker(Worker &&) noexcept = default;
    void join() { thread.join(); }
    void request_stop() { stopped->store(true); }
    ~Worker() {
        if (thread.joinable()) {
            request_stop();
            join();
        }
    }
};
} // namespace biosphere
