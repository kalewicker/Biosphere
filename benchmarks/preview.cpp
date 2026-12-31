// REN09. Real CPU Gray-Scott producer, single newest pending frame, independent consumer.
#include "compute/api/field.hpp"
#include "core/api.hpp"
#include <SDL.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <iostream>
#include <mutex>
#include <sys/resource.h>
#include "core/worker.hpp"
#include <vector>
#ifdef __APPLE__
#include <objc/message.h>
#include <objc/runtime.h>
#endif

using namespace biosphere;
using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;
constexpr unsigned width = 1024, pixels = width * width;
static int64_t elapsed(Clock::time_point start) {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start).count();
}
static void check(bool ok) {
    if (!ok)
        throw std::runtime_error(SDL_GetError());
}
struct Display {
    SDL_Window *window = nullptr;
    SDL_Renderer *renderer = nullptr;
    SDL_Texture *texture = nullptr;
    std::string driver;
    uint64_t device_peak = 0;
    void open(bool software) {
        check(SDL_Init(SDL_INIT_VIDEO) == 0);
        window = SDL_CreateWindow("Biosphere | REN09 Gray-Scott preview", SDL_WINDOWPOS_CENTERED,
                                  SDL_WINDOWPOS_CENTERED, width, width,
                                  software ? SDL_WINDOW_HIDDEN : SDL_WINDOW_SHOWN);
        check(window);
        renderer =
            SDL_CreateRenderer(window, -1,
                               software ? SDL_RENDERER_SOFTWARE
                                        : SDL_RENDERER_ACCELERATED | SDL_RENDERER_PRESENTVSYNC);
        check(renderer);
        SDL_RendererInfo info{};
        check(SDL_GetRendererInfo(renderer, &info) == 0);
        if (!software && !(info.flags & SDL_RENDERER_PRESENTVSYNC))
            throw std::runtime_error("Missing vsync");
        driver = info.name;
        texture = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_STREAMING,
                                    width, width);
        check(texture);
    }
    void sample() {
#ifdef __APPLE__
        if (auto layer = SDL_RenderGetMetalLayer(renderer)) {
            auto send = reinterpret_cast<uintptr_t (*)(void *, SEL)>(objc_msgSend);
            auto device = reinterpret_cast<void *>(send(layer, sel_registerName("device")));
            device_peak = std::max<uint64_t>(
                device_peak, send(device, sel_registerName("currentAllocatedSize")));
        }
#endif
    }
    ~Display() {
        if (texture)
            SDL_DestroyTexture(texture);
        if (renderer)
            SDL_DestroyRenderer(renderer);
        if (window)
            SDL_DestroyWindow(window);
        if (SDL_WasInit(SDL_INIT_VIDEO))
            SDL_Quit();
    }
};

struct Page {
    std::vector<uint32_t> rgba = std::vector<uint32_t>(pixels);
    unsigned tick = 0;
};

static Json run(const std::string &mode, bool software, unsigned steps) {
    bool view = mode == "local" || mode == "slow";
    bool file = mode == "export";
    if (!view && !file && mode != "none")
        throw std::runtime_error("Expected none, local, slow or export");
    Display display;
    if (view)
        display.open(software);
    std::unique_ptr<FILE, decltype(&fclose)> stream(file ? std::tmpfile() : nullptr, fclose);
    if (file && !stream)
        throw std::runtime_error("Cannot open temporary export");
    field::Grid grid{width, width};
    std::vector<field::Cell> cells(pixels);
    for (unsigned y = 0; y < width; y++)
        for (unsigned x = 0; x < width; x++)
            if (x % 64 < 16 && y % 64 < 16)
                cells[y * width + x] = {.5f, .25f};
    auto solver = field::cpu(grid, cells), background = field::cpu(grid, cells);
    Page produce, pending, consume;
    std::mutex mutex;
    std::atomic<bool> done = false;
    std::atomic<unsigned> loads = 0;
    std::vector<int64_t> commits, issued;
    std::vector<unsigned> acknowledged;
    Json frames = Json::array(), inputs = Json::array();
    unsigned offered = 0, skips = 0, missed = 0;
    std::span<const field::Cell> last;
    biosphere::Worker campaign([&](biosphere::Worker::Token stop) {
        while (!stop.stop_requested()) {
            background->step();
            ++loads;
        }
    });
    while (!loads)
        std::this_thread::sleep_for(1ms);
    auto start = Clock::now();
    // Independent injection avoids locking input phase to the preview clock.
    std::atomic<bool> ready = !view, injection_failed = false;
    biosphere::Worker injector([&](biosphere::Worker::Token stop) {
        auto next = start;
        while (view && !done && !stop.stop_requested()) {
            SDL_Event event{};
            event.type = SDL_USEREVENT;
            event.user.code = int(issued.size());
            issued.push_back(elapsed(start));
            if (SDL_PushEvent(&event) != 1)
                injection_failed = true;
            ready = true;
            next += 47ms;
            std::this_thread::sleep_until(next);
        }
    });
    while (!ready)
        std::this_thread::yield();
    biosphere::Worker producer([&](biosphere::Worker::Token stop) {
        auto next = start;
        for (unsigned i = 1; i <= steps && !stop.stop_requested(); i++) {
            last = solver->step();
            commits.push_back(elapsed(start));
            auto now = Clock::now();
            if (mode == "none" || now < next)
                continue;
            next += 25ms;
            while (next <= now) {
                next += 25ms;
                ++missed;
            }
            for (size_t j = 0; j < last.size(); j++) {
                auto v = uint32_t(std::clamp(last[j].v * 600.f, 0.f, 255.f));
                produce.rgba[j] = 0xff10263bu + (v << 16) + (v / 2 << 8);
            }
            produce.tick = i;
            std::lock_guard lock(mutex);
            if (pending.tick)
                ++skips;
            std::swap(produce, pending);
            ++offered;
        }
        done = true;
    });
    while (true) {
        bool finished = done.load();
        {
            std::lock_guard lock(mutex);
            if (pending.tick)
                std::swap(consume, pending);
        }
        if (view) {
            SDL_Event event;
            while (SDL_PollEvent(&event)) {
                if (event.type == SDL_QUIT)
                    throw std::runtime_error("Preview closed");
                if (event.type == SDL_USEREVENT)
                    acknowledged.push_back(unsigned(event.user.code));
            }
        }
        if (!consume.tick) {
            if (finished)
                break;
            std::this_thread::sleep_for(1ms);
            continue;
        }
        auto begin = elapsed(start);
        if (view) {
            check(SDL_UpdateTexture(display.texture, nullptr, consume.rgba.data(), width * 4) == 0);
            check(SDL_RenderCopy(display.renderer, display.texture, nullptr, nullptr) == 0);
            check(SDL_SetRenderDrawColor(display.renderer, 255, 255, 255, 255) == 0);
            for (unsigned id : acknowledged) {
                SDL_Rect marker{int(8 + (id * 17) % 688), 12, 12, 12};
                check(SDL_RenderFillRect(display.renderer, &marker) == 0);
            }
            SDL_RenderPresent(display.renderer);
        } else if (std::fwrite(consume.rgba.data(), 4, pixels, stream.get()) != pixels)
            throw std::runtime_error("Export failed");
        auto end = elapsed(start);
        if (view)
            display.sample();
        for (unsigned id : acknowledged)
            inputs.push_back({id, end});
        acknowledged.clear();
        frames.push_back({consume.tick, begin, end});
        consume.tick = 0;
        if (mode == "slow")
            std::this_thread::sleep_for(100ms);
    }
    if (file && std::fflush(stream.get()))
        throw std::runtime_error("Export flush failed");
    auto wall = elapsed(start);
    producer.join();
    campaign.request_stop();
    campaign.join();
    injector.join();
    if (injection_failed)
        throw std::runtime_error("Input injection failed");
    if (commits.size() != steps || skips + frames.size() != offered)
        throw std::runtime_error("Incomplete run");
    rusage memory{};
    if (getrusage(RUSAGE_SELF, &memory))
        throw std::runtime_error("Memory accounting unavailable");
    uint64_t rss = memory.ru_maxrss;
#ifndef __APPLE__
    rss *= 1024;
#endif
    return {{"mode", mode},
            {"renderer", display.driver},
            {"background_steps", loads.load()},
            {"commits_ns", commits},
            {"elapsed_ns", wall},
            {"frames", frames},
            {"input_ns", inputs},
            {"issued_ns", issued},
            {"offered", offered},
            {"missed_deadlines", missed},
            {"producer_skips", skips},
            {"host_peak_bytes", rss},
            {"device_sampled_peak_bytes", display.device_peak},
            {"state_sha256",
             digest(std::string(reinterpret_cast<const char *>(last.data()), last.size_bytes()))}};
}
int main(int argc, char **argv) {
    try {
        if (argc != 3 || (std::string(argv[2]) != "display" && std::string(argv[2]) != "smoke"))
            return 2;
        bool smoke = std::string(argv[2]) == "smoke";
        std::cout << run(argv[1], smoke, smoke ? 32 : 1536).dump() << '\n';
        return 0;
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
