#include "compute/api/recursive.hpp"
#include "recursive_msl.hpp"
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <cstring>
#include <stdexcept>

namespace biosphere::recursive {
namespace {
class Metal final : public Device {
    id<MTLDevice> gpu;
    id<MTLCommandQueue> queue;
    id<MTLComputePipelineState> pipeline;
  public:
    Metal() {
        @autoreleasepool {
            gpu = MTLCreateSystemDefaultDevice();
            if (!gpu)
                throw std::runtime_error("no Metal device");
            NSError *error = nil;
            auto library = [gpu newLibraryWithSource:[NSString stringWithUTF8String:recursive_source]
                                             options:nil error:&error];
            if (!library)
                throw std::runtime_error(error.localizedDescription.UTF8String);
            auto kernel = [library newFunctionWithName:@"recursive_dispatch"];
            if (!kernel)
                throw std::runtime_error("missing Metal recursive update kernel");
            pipeline = [gpu newComputePipelineStateWithFunction:kernel error:&error];
            if (!pipeline)
                throw std::runtime_error(error.localizedDescription.UTF8String);
            queue = [gpu newCommandQueue];
            width = pipeline.threadExecutionWidth;
            if (!queue || !width || width > pipeline.maxTotalThreadsPerThreadgroup)
                throw std::runtime_error("invalid Metal recursive queue or width");
            backend = "metal";
            device = gpu.name.UTF8String;
            runtime = [NSProcessInfo processInfo].operatingSystemVersionString.UTF8String;
        }
    }
    id<MTLBuffer> storage;
    void allocate(unsigned bytes) override {
        storage = [gpu newBufferWithLength:bytes options:MTLResourceStorageModeShared];
        if (!storage)
            throw std::runtime_error("Metal recursive allocation failed");
    }
    void upload(unsigned offset, const void *src, unsigned bytes) override {
        std::memcpy(static_cast<char *>(storage.contents) + offset, src, bytes);
    }
    void download(unsigned offset, void *dst, unsigned bytes) override {
        std::memcpy(dst, static_cast<char *>(storage.contents) + offset, bytes);
    }
    void dispatch(unsigned nodes, unsigned count, unsigned generation) override {
        @autoreleasepool {
            auto command = [queue commandBuffer];
            auto encoder = [command computeCommandEncoder];
            if (!encoder)
                throw std::runtime_error("Metal recursive encoder unavailable");
            const unsigned args[] = {nodes, count, generation, 0};
            [encoder setComputePipelineState:pipeline];
            [encoder setBuffer:storage offset:0 atIndex:0];
            [encoder setBytes:args length:sizeof(args) atIndex:1];
            [encoder dispatchThreadgroups:MTLSizeMake((count+width-1)/width, 1, 1)
                    threadsPerThreadgroup:MTLSizeMake(width, 1, 1)];
            [encoder endEncoding];
            [command commit];
            [command waitUntilCompleted];
            if (command.status != MTLCommandBufferStatusCompleted)
                throw std::runtime_error("Metal recursive dispatch failed");
        }
    }
};
} // namespace
std::unique_ptr<Device> accelerator() { return std::make_unique<Metal>(); }
} // namespace biosphere::recursive
