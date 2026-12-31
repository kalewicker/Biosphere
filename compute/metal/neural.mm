#include "compute/api/neural.hpp"
#include "neural_msl.hpp"
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <cstring>
#include <stdexcept>

namespace biosphere::neural {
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
            MTLCompileOptions *options = [MTLCompileOptions new];
            if (@available(macOS 15.0, *))
                options.mathMode = MTLMathModeSafe;
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
            else
                options.fastMathEnabled = NO;
#pragma clang diagnostic pop
            NSError *error = nil;
            auto library = [gpu newLibraryWithSource:[NSString stringWithUTF8String:neural_source]
                                             options:options error:&error];
            if (!library)
                throw std::runtime_error(error.localizedDescription.UTF8String);
            auto kernel = [library newFunctionWithName:@"neural_update"];
            if (!kernel)
                throw std::runtime_error("missing Metal neural update kernel");
            pipeline = [gpu newComputePipelineStateWithFunction:kernel error:&error];
            if (!pipeline)
                throw std::runtime_error(error.localizedDescription.UTF8String);
            queue = [gpu newCommandQueue];
            width = pipeline.threadExecutionWidth;
            if (!queue || !width || width > pipeline.maxTotalThreadsPerThreadgroup)
                throw std::runtime_error("invalid Metal neural queue or width");
            backend = "metal";
            device = gpu.name.UTF8String;
            runtime = [NSProcessInfo processInfo].operatingSystemVersionString.UTF8String;
        }
    }
    void execute(std::vector<float> &data, uint32_t n, uint32_t m, bool learn) override {
        @autoreleasepool {
            auto bytes = data.size() * sizeof(float);
            auto storage = [gpu newBufferWithBytes:data.data() length:bytes
                                          options:MTLResourceStorageModeShared];
            auto command = [queue commandBuffer];
            if (!storage || !command)
                throw std::runtime_error("Metal neural allocation failed");
            for (unsigned phase = 0; phase < (learn && m ? 2u : 1u); ++phase) {
                auto encoder = [command computeCommandEncoder];
                if (!encoder)
                    throw std::runtime_error("Metal neural encoder unavailable");
                const unsigned args[] = {n, m, phase, 0};
                unsigned count = phase ? m : n;
                [encoder setComputePipelineState:pipeline];
                [encoder setBuffer:storage offset:0 atIndex:0];
                [encoder setBytes:args length:sizeof(args) atIndex:1];
                [encoder dispatchThreadgroups:MTLSizeMake((count+width-1)/width, 1, 1)
                        threadsPerThreadgroup:MTLSizeMake(width, 1, 1)];
                [encoder endEncoding];
                ++dispatches;
            }
            [command commit];
            [command waitUntilCompleted];
            if (command.status != MTLCommandBufferStatusCompleted)
                throw std::runtime_error("Metal neural dispatch failed");
            std::memcpy(data.data(), storage.contents, bytes);
        }
    }
};
} // namespace
std::unique_ptr<Device> accelerator() { return std::make_unique<Metal>(); }
} // namespace biosphere::neural
