#pragma once
#include "core/api.hpp"
#include "compute/api/meter.hpp"
#include <chrono>
#include <condition_variable>
#include <deque>
#include <mutex>
#include <thread>

namespace biosphere::storage {
struct Pressure : std::runtime_error {
    Pressure() : std::runtime_error("storage pressure, protective checkpoint committed") {}
};
int failure(const std::exception &error);
Json project(const Json &plan);
// The long Life prefix has at most eight digits and a comma per tick.
constexpr uint64_t life_manifest_bytes(uint64_t stop) {
    return stop <= 256 ? 4096 : 4096 + 9 * stop;
}
// Two finite FP32 channels serialized as JSON numbers at each logical step.
constexpr uint64_t field_manifest_bytes(uint64_t stop) {
    auto bytes = 1024 + 56 * (stop + 1);
    return bytes < 4096 ? 4096 : bytes;
}

// One producer, one consumer. The byte and item limits include the active write.
// Checkpoints are synchronous barriers, never queued behind an unbounded trace.
class Writer {
    using Clock = std::chrono::steady_clock;
    struct Item {
        fs::path path;
        std::string bytes;
        Clock::time_point queued;
    };
    using Sink = void (*)(const fs::path &, const std::string &);
    const Sink sink;
    const fs::path output;
    const uint64_t capacity;
    const Clock::time_point started = Clock::now();
    std::mutex mutex;
    std::condition_variable changed;
    std::deque<Item> queue;
    std::exception_ptr error;
    bool closing = false, warned = false;
    uint64_t wait_ns = 0;
    uint64_t pending = 0, peak = 0, outstanding = 0, waits = 0, max_latency = 0;
    uint64_t payload = 0, retained = 0, limit = 0, floor = 0, warn = 70, protect = 85;
    std::thread consumer;
    void consume();

  public:
    Writer(const fs::path &folder, uint64_t largest, const Json &policy = Json::object(),
           Sink sink = publish);
    ~Writer();
    void enqueue(const fs::path &path, std::string bytes);
    void drain();
    bool pressure(uint64_t next, uint64_t recovery);
    void committed(uint64_t bytes, uint64_t retired = 0, uint64_t manifest = 4096);
    void finish(bool stopped = false, const Meter *meter = nullptr);
};
Json policy();
} // namespace biosphere::storage
