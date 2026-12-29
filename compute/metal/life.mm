#include "compute/api/life.hpp"
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdexcept>

namespace biosphere::life {
namespace {
#include "life_msl.hpp"

class Metal final : public Backend {
    Grid grid;
    id<MTLCommandQueue> queue;
    id<MTLLibrary> library;
    id<MTLComputePipelineState> pipeline, localPipeline, regionalPipeline;
    id<MTLBuffer> current, next, total;
    Dispatch info;
    void dispatch(bool advance, const Program *program = nullptr, id<MTLBuffer> regional = nil) {
        @autoreleasepool {
            *static_cast<uint32_t *>(total.contents) = 0;
            auto command = [queue commandBuffer];
            auto encoder = [command computeCommandEncoder];
            if (!encoder)
                throw std::runtime_error("Metal command allocation failed");
            const uint32_t args[] = {grid.width, grid.height, static_cast<uint32_t>(grid.boundary),
                                     advance};
            [encoder setComputePipelineState:(regional  ? regionalPipeline
                                              : program ? localPipeline
                                                        : pipeline)];
            [encoder setBuffer:current offset:0 atIndex:0];
            [encoder setBuffer:next offset:0 atIndex:1];
            [encoder setBuffer:total offset:0 atIndex:2];
            [encoder setBytes:args length:sizeof(args) atIndex:3];
            const uint32_t rule[] = {grid.birth, grid.survival};
            if (regional)
                [encoder setBuffer:regional offset:0 atIndex:4];
            else if (program)
                [encoder setBytes:program length:sizeof(*program) atIndex:4];
            else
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
            library = [device newLibraryWithSource:[NSString stringWithUTF8String:source]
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
    void expression(const Program &program) override {
        @autoreleasepool {
            if (!localPipeline) {
                NSError *error = nil;
                auto function = [library newFunctionWithName:@"local_step"];
                if (!function)
                    throw std::runtime_error("missing Metal local_step");
                localPipeline = [queue.device newComputePipelineStateWithFunction:function
                                                                            error:&error];
                if (!localPipeline)
                    throw std::runtime_error(error.localizedDescription.UTF8String);
                if (info.group_width > localPipeline.maxTotalThreadsPerThreadgroup)
                    throw std::runtime_error("invalid Metal expression group width");
                info.kernel = "local_step";
            }
            dispatch(true, &program);
        }
    }
    void regional(std::span<const uint8_t> plan) override {
        @autoreleasepool {
            if (!regionalPipeline) {
                NSError *error = nil;
                auto function = [library newFunctionWithName:@"regional_step"];
                if (!function)
                    throw std::runtime_error("missing Metal regional_step");
                regionalPipeline = [queue.device newComputePipelineStateWithFunction:function
                                                                               error:&error];
                if (!regionalPipeline)
                    throw std::runtime_error(error.localizedDescription.UTF8String);
                if (info.group_width > regionalPipeline.maxTotalThreadsPerThreadgroup)
                    throw std::runtime_error("invalid Metal regional group width");
            }
            auto buffer = [queue.device newBufferWithBytes:plan.data()
                                                    length:plan.size()
                                                   options:MTLResourceStorageModeShared];
            if (!buffer)
                throw std::runtime_error("Metal regional allocation failed");
            info.kernel = "regional_step";
            meter.uploaded_bytes += plan.size();
            info.buffer_bytes = grid.size() * 2 + 4 + plan.size();
            meter.device_peak_bytes = std::max(meter.device_peak_bytes, info.buffer_bytes);
            dispatch(true, nullptr, buffer);
        }
    }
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
