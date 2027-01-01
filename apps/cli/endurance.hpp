#pragma once
#include "compute/api/life.hpp"
#include <algorithm>
#include <charconv>
#include <chrono>
#include <fstream>
#include <nlohmann/json.hpp>
#include <vector>
#if defined(__APPLE__)
#include <mach/mach.h>
#elif defined(__linux__)
#include <unistd.h>
#elif defined(_WIN32)
#include <windows.h>
#include <psapi.h>
#endif

namespace biosphere::life {
inline uint64_t resident_bytes() {
#if defined(__APPLE__)
    mach_task_basic_info_data_t info{};
    mach_msg_type_number_t size = MACH_TASK_BASIC_INFO_COUNT;
    if (task_info(mach_task_self(), MACH_TASK_BASIC_INFO, reinterpret_cast<task_info_t>(&info),
                  &size) == KERN_SUCCESS)
        return info.resident_size;
#elif defined(__linux__)
    uint64_t total, pages;
    auto page_size = sysconf(_SC_PAGESIZE);
    if (page_size > 0 && std::ifstream("/proc/self/statm") >> total >> pages)
        return pages * page_size;
#elif defined(_WIN32)
    PROCESS_MEMORY_COUNTERS usage{};
    if (GetProcessMemoryInfo(GetCurrentProcess(), &usage, sizeof(usage)))
        return usage.WorkingSetSize;
#endif
    throw std::runtime_error("resident memory unavailable");
}

inline nlohmann::json endurance(Factory &factory, std::string_view requested, std::string_view arg,
                                const char *journal = nullptr) {
    using Clock = std::chrono::steady_clock;
    unsigned seconds = 0;
    auto end = arg.data() + arg.size();
    auto parsed = std::from_chars(arg.data(), end, seconds);
    if (parsed.ec != std::errc{} || parsed.ptr != end || seconds < 1 || seconds > 86400)
        throw std::runtime_error("expected 1 to 86400 seconds");
    std::ofstream log;
    if (journal) {
        log.exceptions(std::ios::failbit | std::ios::badbit);
        log.open(journal, std::ios::app);
    }
    Grid grid{64, 64, Boundary::periodic};
    std::vector<uint8_t> expected(grid.size());
    auto translate = [&](unsigned shift) {
        std::fill(expected.begin(), expected.end(), 0);
        for (unsigned i : {1, 66, 128, 129, 130})
            expected[((i / 64 + shift) % 64) * 64 + (i + shift) % 64] = 1;
    };
    translate(0);
    auto backend = factory(grid, expected);
    auto initial = backend->receipt();
    if (backend->name() != requested || !initial.buffer_bytes)
        throw std::runtime_error("invalid endurance placement");
    uint64_t steps = 0;
    auto block = [&] {
        for (int i = 0; i < 64; ++i)
            backend->step();
        steps += 64;
        translate((steps / 4) % 64);
        auto receipt = backend->receipt();
        auto cells = backend->cells();
        if (receipt.steps != steps || receipt.buffer_bytes != initial.buffer_bytes ||
            backend->count() != 5 ||
            !std::equal(cells.begin(), cells.end(), expected.begin(), expected.end()))
            throw std::runtime_error("endurance mismatch at step " + std::to_string(steps));
    };
    for (int i = 0; i < 4; ++i)
        block();
    auto baseline = resident_bytes(), peak = baseline, last = baseline;
    unsigned samples = 1;
    auto start = Clock::now(), sampled = start, now = start;
    auto record = [&] {
        if (!journal)
            return;
        auto wall = std::chrono::system_clock::now().time_since_epoch();
        using Ns = std::chrono::nanoseconds;
        log << nlohmann::json{{"phase", "life"},
                              {"elapsed_ns", std::chrono::duration_cast<Ns>(now - start).count()},
                              {"wall_ns", std::chrono::duration_cast<Ns>(wall).count()},
                              {"steps", steps - 256},
                              {"rss_bytes", last}}
                   .dump()
            << std::endl;
    };
    record();
    auto deadline = start + std::chrono::seconds(seconds);
    do {
        block();
        now = Clock::now();
        if (now >= deadline || now - sampled >= std::chrono::seconds(1)) {
            last = resident_bytes();
            peak = std::max(peak, last);
            ++samples;
            record();
            sampled = now;
            if (peak > baseline + 32 * 1024 * 1024)
                throw std::runtime_error("resident memory grew by " + std::to_string(peak - baseline) +
                                         " bytes at step " + std::to_string(steps));
        }
    } while (now < deadline);
    return {{"backend", requested}, {"device", initial.device}, {"runtime", initial.runtime},
            {"kernel", initial.kernel}, {"buffer_bytes", initial.buffer_bytes},
            {"seconds", std::chrono::duration<double>(now - start).count()},
            {"warmup_steps", 256}, {"measured_steps", steps - 256}, {"rss_samples", samples},
            {"baseline_bytes", baseline}, {"peak_sample_bytes", peak}, {"final_bytes", last}};
}
} // namespace biosphere::life
