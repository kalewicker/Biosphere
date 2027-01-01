#include "io/storage/writer.hpp"
#include "engines/lattice/life.hpp"
#include <algorithm>
#include <cerrno>
#include <cstdlib>
#include <iostream>
#include <system_error>
#ifdef _WIN32
#include <windows.h>
#include <psapi.h>
#else
#include <sys/resource.h>
#endif

namespace biosphere::storage {
namespace {
constexpr uint64_t mib = 1 << 20;
uint64_t capacity_for(uint64_t largest) {
    return std::max(largest, std::min(2 * largest, 2 * mib));
}
} // namespace

Json policy() {
    auto raw = std::getenv("BIOSPHERE_WRITER_POLICY");
    return raw ? parse_json(raw) : Json::object();
}

int failure(const std::exception &error) {
    std::cerr << error.what() << '\n';
    if (dynamic_cast<const Pressure *>(&error))
        return 75;
    auto sys = dynamic_cast<const std::system_error *>(&error);
#ifdef _WIN32
    if (sys && sys->code().category() == std::system_category() &&
        (sys->code().value() == ERROR_DISK_FULL || sys->code().value() == ERROR_HANDLE_DISK_FULL ||
         sys->code().value() == ERROR_DISK_QUOTA_EXCEEDED || sys->code().value() == ERROR_FILE_TOO_LARGE))
        return 74;
#else
    if (sys && sys->code().value() == EDQUOT)
        return 74;
#endif
    if (sys && (sys->code() == std::errc::no_space_on_device || sys->code() == std::errc::file_too_large))
        return 74;
    return 1;
}

Writer::Writer(const fs::path &folder, uint64_t largest, const Json &config, Sink write)
    : sink(write), output(folder), capacity(capacity_for(largest)) {
    fs::create_directories(output);
    limit = config.value("limit_bytes", uint64_t{0});
    floor = config.value("reserve_bytes", uint64_t{0});
    warn = config.value("warn_percent", 70);
    protect = config.value("protect_percent", 85);
    if (!largest || largest > 17 * mib || !warn || warn >= protect || protect > 100 ||
        limit > (1ull << 51) || floor > (1ull << 51))
        throw std::runtime_error("invalid storage policy");
    consumer = std::thread(&Writer::consume, this);
}
Writer::~Writer() {
    {
        std::lock_guard lock(mutex);
        closing = true;
    }
    changed.notify_all();
    consumer.join();
}

void Writer::consume() {
    std::unique_lock lock(mutex);
    for (;;) {
        changed.wait(lock, [&] { return closing || !queue.empty(); });
        if (queue.empty())
            return;
        auto item = std::move(queue.front());
        queue.pop_front();
        lock.unlock();
        try {
            sink(item.path, item.bytes);
        } catch (...) {
            lock.lock();
            error = std::current_exception();
            changed.notify_all();
            return;
        }
        const auto size = item.bytes.size();
        std::string().swap(item.bytes);
        lock.lock();
        auto us = std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() - item.queued);
        max_latency = std::max(max_latency, static_cast<uint64_t>(us.count()));
        pending -= size;
        --outstanding;
        changed.notify_all();
    }
}

void Writer::enqueue(const fs::path &path, std::string bytes) {
    if (bytes.size() > capacity)
        throw std::runtime_error("artifact exceeds bounded writer capacity");
    std::unique_lock lock(mutex);
    auto ready = [&] { return error || (outstanding < 2 && bytes.size() <= capacity - pending); };
    if (!ready()) {
        ++waits;
        auto before = Clock::now();
        changed.wait(lock, ready);
        wait_ns += Meter::since(before);
    }
    if (error)
        std::rethrow_exception(error);
    ++outstanding;
    pending += bytes.size();
    peak = std::max(peak, pending);
    payload += bytes.size();
    retained += bytes.size();
    queue.push_back({path, std::move(bytes), Clock::now()});
    changed.notify_all();
}

void Writer::drain() {
    std::unique_lock lock(mutex);
    if (outstanding) {
        auto before = Clock::now();
        changed.wait(lock, [&] { return error || !outstanding; });
        wait_ns += Meter::since(before);
    }
    if (error)
        std::rethrow_exception(error);
}

bool Writer::pressure(uint64_t next, uint64_t recovery) {
    std::lock_guard lock(mutex);
    if (error)
        std::rethrow_exception(error);
    auto projected = retained + next + recovery;
    if (limit && projected * 100 >= limit * warn && !warned) {
        warned = true;
        std::cerr << "storage warning: projected " << projected << " of " << limit << " bytes\n";
    }
    return (limit && projected * 100 >= limit * protect) ||
           fs::space(output).available < floor + pending + next + recovery;
}

void Writer::committed(uint64_t bytes, uint64_t retired, uint64_t manifest) {
    payload += bytes;
    retained = retained + bytes + manifest - retired;
}

void Writer::finish(bool stopped, const Meter *meter) {
    drain();
    auto elapsed = std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() - started);
    Json stats = {{"capacity_bytes", capacity},
                  {"peak_pending_bytes", peak},
                  {"pending_bytes", pending},
                  {"backpressure_waits", waits},
                  {"max_queue_to_write_us", max_latency},
                  {"elapsed_us", elapsed.count()},
                  {"payload_bytes", payload},
                  {"estimated_retained_bytes", retained},
                  {"bytes_per_second", payload * 1000000 / std::max<int64_t>(1, elapsed.count())},
                  {"limit_bytes", limit},
                  {"reserve_bytes", floor},
                  {"warn_percent", warn},
                  {"protect_percent", protect},
                  {"warning", warned},
                  {"protective_stop", stopped}};
    if (meter) {
        Json rss;
#ifdef _WIN32
        PROCESS_MEMORY_COUNTERS usage{};
        if (GetProcessMemoryInfo(GetCurrentProcess(), &usage, sizeof(usage)))
            rss = usage.PeakWorkingSetSize;
#else
        struct rusage usage {};
        if (getrusage(RUSAGE_SELF, &usage) == 0) {
            uint64_t bytes = usage.ru_maxrss;
#ifndef __APPLE__
            bytes *= 1024;
#endif
            rss = bytes;
        }
#endif
        stats["meter"] = {{"version", 1},
                          {"host_elapsed_ns", Meter::since(meter->started)},
                          {"host_peak_rss_bytes", rss},
                          {"writer_wait_ns", wait_ns},
                          {"observer_ns", meter->observer_ns},
                          {"attempted", meter->attempted},
                          {"accepted", meter->accepted},
                          {"committed", meter->committed},
                          {"steps", meter->steps},
                          {"gpu_commands", meter->commands},
                          {"gpu_untimed", meter->untimed},
                          {"gpu_ns", meter->gpu_ns},
                          {"device_peak_bytes", meter->device_peak_bytes},
                          {"upload_bytes", meter->uploaded_bytes},
                          {"download_bytes", meter->downloaded_bytes}};
    }
    publish(output / "writer.json", stats.dump() + "\n");
    if (stopped)
        throw Pressure();
}

Json project(const Json &plan) {
    const auto &recipe = plan.at("recipe");
    const auto &record = recipe.at("record");
    const auto &model = recipe.at("model");
    const auto &p = model.at("parameters");
    auto jobs = plan.at("jobs").size();
    uint64_t stop = recipe.at("execution").at("stop").at("at"),
             period = record.at("checkpoint_every");
    uint64_t frame = 0, files = 0, log = 0, commits = 0, manifest = 4096;
    Json result = Json::object();
    if (plan.at("profile") == "life") {
        result = life::storage_plan(recipe, jobs);
        manifest = life_manifest_bytes(stop);
        frame = life::grid_of(model).size() + 28;
        files = result.at("snapshot_bytes_upper_bound").get<uint64_t>() / frame;
        commits = result.at("retained_checkpoints").size() * jobs + 2;
    } else if (plan.at("profile") == "field") {
        manifest = field_manifest_bytes(stop);
        frame = 36 + 8ull * p.at("width").get<uint64_t>() * p.at("height").get<uint64_t>();
        uint64_t every = record.at("snapshot_every");
        for (uint64_t t = 0; t <= stop; ++t) {
            bool save = t == stop || t % period == 0;
            if (save)
                commits += jobs;
            if (save || t % every == 0)
                files += jobs;
        }
    } else {
        auto n = model.at("initial").at("edges").size();
        bool grow = p.at("rule") == "double_live";
        frame = 28 + 16 * (grow ? p.at("edge_cap").get<uint64_t>() : n);
        // Every ordered pair may appear once among candidates and once
        // among winners/losers. IDs are unsigned 32-bit decimal numbers.
        if (grow)
            manifest += 35 * p.at("edge_cap").get<uint64_t>();
        else
            log = 128 + 48 * n * n;
        commits = files = jobs * (2 + stop / period);
    }
    result["frame_bytes_upper_bound"] = frame;
    result["snapshot_bytes_upper_bound"] = frame * files;
    result["decision_bytes_upper_bound"] = log * jobs * stop;
    result["manifest_bytes_upper_bound"] = manifest * commits;
    // Reserve both encodings for every 64-sample chunk, including step zero.
    uint64_t segments = jobs * (plan.at("profile") == "field" ? 2 : 1) * (1 + stop / 64) * 65536;
    result["segment_bytes_upper_bound"] = segments;
    result["projected_bytes"] = segments + frame * files + log * jobs * stop + manifest * commits;
    result["writer_capacity_bytes"] = capacity_for(std::max(frame, log));
    return result;
}
} // namespace biosphere::storage
