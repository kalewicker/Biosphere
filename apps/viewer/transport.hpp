#pragma once
#include "engines/coupled/transport.hpp"
#ifdef BIOSPHERE_SDL
#include <SDL.h>
#endif
#include <stdexcept>
#include <string>
namespace biosphere::transport {
#ifdef BIOSPHERE_SDL
class Viewer {
    SDL_Window *window = nullptr;
    SDL_Renderer *renderer = nullptr;
    SDL_Texture *texture = nullptr;
    std::vector<uint32_t> pixels;
    static void check(bool ok) {
        if (!ok)
            throw std::runtime_error(SDL_GetError());
    }

  public:
    std::string driver;
    void open(bool software) {
        check(SDL_Init(SDL_INIT_VIDEO) == 0);
        window = SDL_CreateWindow("Biosphere | Live resource field and carriers",
                                  SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED, 512, 512,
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
            throw std::runtime_error("viewer requires vsync");
        driver = info.name;
        texture = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_STREAMING,
                                    128, 128);
        check(texture);
        pixels.resize(128 * 128);
    }
    void draw(const World &w) {
        SDL_Event event;
        while (SDL_PollEvent(&event))
            if (event.type == SDL_QUIT)
                throw std::runtime_error("viewer closed before horizon");
        for (size_t i = 0; i < pixels.size(); ++i) {
            auto u = uint32_t(std::min(w.cells.at(i).u, 1.f) * 180);
            pixels[i] = 0xff091732u + (u << 8) + u;
        }
        check(SDL_UpdateTexture(texture, nullptr, pixels.data(), 128 * 4) == 0);
        check(SDL_RenderCopy(renderer, texture, nullptr, nullptr) == 0);
        for (size_t i = 0; i < w.cargo.size(); ++i) {
            auto v = w.particles.position[i];
            SDL_Rect dot{int(v.x * 4) - 2, int(v.y * 4) - 2, 5, 5};
            check(SDL_SetRenderDrawColor(renderer, 255, 120 + int(120 * w.cargo[i]), 75, 255) == 0);
            check(SDL_RenderFillRect(renderer, &dot) == 0);
        }
        SDL_RenderPresent(renderer);
    }
    ~Viewer() {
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
#else
struct Viewer {
    std::string driver;
    void open(bool) { throw std::runtime_error("build with SDL2 to use the transport viewer"); }
    void draw(const World &) {}
};
#endif
} // namespace biosphere::transport
