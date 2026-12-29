#include "compute/api/life.hpp"
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdexcept>

namespace biosphere::life {
namespace {
constexpr auto source = R"msl(
#include <metal_stdlib>
using namespace metal;
kernel void life_step(device const uchar *src [[buffer(0)]],
                      device uchar *dst [[buffer(1)]],
                      device atomic_uint *live [[buffer(2)]],
                      constant uint4 &args [[buffer(3)]],
                      constant uint2 &rule [[buffer(4)]],
                      uint i [[thread_position_in_grid]]) {
    if (i >= args.x * args.y) return;
    uchar value = src[i];
    if (args.w) {
        int w = int(args.x), h = int(args.y);
        int x = int(i % args.x), y = int(i / args.x);
        uint n = 0;
        for (int dy = -1; dy <= 1; ++dy) {
            for (int dx = -1; dx <= 1; ++dx) {
                if (dx == 0 && dy == 0) continue;
                int a = x + dx, b = y + dy;
                if (args.z) {
                    a = (a + w) % w;
                    b = (b + h) % h;
                } else if (a < 0 || a >= w || b < 0 || b >= h) continue;
                n += src[b*w+a];
            }
        }
        value = uchar(((value ? rule.y : rule.x) >> n) & 1u);
        dst[i] = value;
    }
    if (value) atomic_fetch_add_explicit(live, 1u, memory_order_relaxed);
}
)msl";

class Metal final : public Backend {
    Grid grid;
    id<MTLCommandQueue> queue;
    id<MTLComputePipelineState> pipeline;
    id<MTLBuffer> current, next, total;
    Dispatch info;
    void dispatch(bool advance) {
        @autoreleasepool {
            *static_cast<uint32_t *>(total.contents) = 0;
            auto command = [queue commandBuffer];
            auto encoder = [command computeCommandEncoder];
            if (!encoder)
                throw std::runtime_error("Metal command allocation failed");
            const uint32_t args[] = {grid.width, grid.height, static_cast<uint32_t>(grid.boundary),
                                     advance};
            [encoder setComputePipelineState:pipeline];
            [encoder setBuffer:current offset:0 atIndex:0];
            [encoder setBuffer:next offset:0 atIndex:1];
            [encoder setBuffer:total offset:0 atIndex:2];
            [encoder setBytes:args length:sizeof(args) atIndex:3];
            const uint32_t rule[] = {grid.birth, grid.survival};
            [encoder setBytes:rule length:sizeof(rule) atIndex:4];
            [encoder dispatchThreadgroups:MTLSizeMake(info.groups, 1, 1)
                    threadsPerThreadgroup:MTLSizeMake(info.group_width, 1, 1)];
            [encoder endEncoding];
            [command commit];
            [command waitUntilCompleted];
            if (command.status != MTLCommandBufferStatusCompleted)
                throw std::runtime_error("Metal life_step failed");
            meter.command(command.GPUStartTime, command.GPUEndTime);
            if (advance) {
                auto old = current;
                current = next;
                next = old;
                ++info.steps;
            }
        }
    }

  public:
    Metal(Grid g, std::span<const uint8_t> initial) : grid(g) {
        @autoreleasepool {
            auto device = MTLCreateSystemDefaultDevice();
            if (!device)
                throw std::runtime_error("no Metal device");
            if (grid.size() > device.maxBufferLength)
                throw std::runtime_error("Metal grid exceeds maxBufferLength");
            NSError *error = nil;
            auto library = [device newLibraryWithSource:[NSString stringWithUTF8String:source]
                                                options:nil
                                                  error:&error];
            if (!library)
                throw std::runtime_error(error.localizedDescription.UTF8String);
            auto function = [library newFunctionWithName:@"life_step"];
            if (!function)
                throw std::runtime_error("missing Metal life_step");
            pipeline = [device newComputePipelineStateWithFunction:function error:&error];
            if (!pipeline)
                throw std::runtime_error(error.localizedDescription.UTF8String);
            queue = [device newCommandQueue];
            current = [device newBufferWithBytes:initial.data()
                                          length:grid.size()
                                         options:MTLResourceStorageModeShared];
            next = [device newBufferWithLength:grid.size() options:MTLResourceStorageModeShared];
            total = [device newBufferWithLength:4 options:MTLResourceStorageModeShared];
            if (!current || !next || !total || !queue)
                throw std::runtime_error("Metal allocation failed");
            auto width = static_cast<uint32_t>(pipeline.threadExecutionWidth);
            if (!width || width > pipeline.maxTotalThreadsPerThreadgroup)
                throw std::runtime_error("invalid Metal group width");
            info = {device.name.UTF8String,
                    "registry " + std::to_string(device.registryID),
                    [NSProcessInfo processInfo].operatingSystemVersionString.UTF8String,
                    "life_step",
                    width,
                    static_cast<uint32_t>((grid.size() + width - 1) / width),
                    0,
                    grid.size() * 2 + 4};
            meter.device_peak_bytes = info.buffer_bytes;
            meter.uploaded_bytes = grid.size();
            dispatch(false);
        }
    }
    std::string_view name() const override { return "metal"; }
    Dispatch receipt() const override { return info; }
    void step() override { dispatch(true); }
    uint32_t count() const override { return *static_cast<const uint32_t *>(total.contents); }
    std::span<const uint8_t> cells() const override {
        return {static_cast<const uint8_t *>(current.contents), static_cast<size_t>(grid.size())};
    }
};
} // namespace
std::unique_ptr<Backend> accelerator(Grid grid, std::span<const uint8_t> initial) {
    return std::make_unique<Metal>(grid, initial);
}
} // namespace biosphere::life
