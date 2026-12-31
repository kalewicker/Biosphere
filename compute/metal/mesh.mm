#include "compute/api/mesh.hpp"
#include "mesh_msl.hpp"
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <cstring>
#include <stdexcept>

namespace biosphere::mesh {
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
            auto library = [gpu newLibraryWithSource:[NSString stringWithUTF8String:mesh_source]
                                             options:options error:&error];
            if (!library)
                throw std::runtime_error(error.localizedDescription.UTF8String);
            auto kernel = [library newFunctionWithName:@"mesh_update"];
            if (!kernel)
                throw std::runtime_error("missing Metal mesh update kernel");
            pipeline = [gpu newComputePipelineStateWithFunction:kernel error:&error];
            if (!pipeline)
                throw std::runtime_error(error.localizedDescription.UTF8String);
            queue = [gpu newCommandQueue];
            width = pipeline.threadExecutionWidth;
            if (!queue || !width || width > pipeline.maxTotalThreadsPerThreadgroup)
                throw std::runtime_error("invalid Metal mesh queue or width");
            backend = "metal";
            device = gpu.name.UTF8String;
            runtime = [NSProcessInfo processInfo].operatingSystemVersionString.UTF8String;
        }
    }
    void execute(std::vector<float> &data, uint32_t n, uint32_t m) override {
        @autoreleasepool {
            auto bytes = data.size() * sizeof(float);
            auto storage = [gpu newBufferWithBytes:data.data() length:bytes
                                          options:MTLResourceStorageModeShared];
            auto command = [queue commandBuffer];
            if (!storage || !command)
                throw std::runtime_error("Metal mesh allocation failed");
            for (unsigned phase = 0; phase < 2u; ++phase) {
                auto encoder = [command computeCommandEncoder];
                if (!encoder)
                    throw std::runtime_error("Metal mesh encoder unavailable");
                const unsigned args[] = {n, m, phase, 0};
                unsigned count = phase ? n : m;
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
                throw std::runtime_error("Metal mesh dispatch failed");
            std::memcpy(data.data(), storage.contents, bytes);
        }
    }
};
} // namespace
std::unique_ptr<Device> accelerator() { return std::make_unique<Metal>(); }
} // namespace biosphere::mesh
