#include "compute/common/hypergraph_dispatch.hpp"
#include "hypergraph_msl.hpp"
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdexcept>

namespace biosphere::hypergraph {
namespace {
class Metal final : public Backend {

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
            auto lib = [gpu newLibraryWithSource:[NSString stringWithUTF8String:hypergraph_source]
                                         options:nil
                                           error:&error];
            if (!lib)
                throw std::runtime_error(error.localizedDescription.UTF8String);
            auto kernel = [lib newFunctionWithName:@"rewrite"];
            if (!kernel)
                throw std::runtime_error("missing Metal rewrite");
            pipeline = [gpu newComputePipelineStateWithFunction:kernel error:&error];
            if (!pipeline)
                throw std::runtime_error(error.localizedDescription.UTF8String);
            queue = [gpu newCommandQueue];

            if (!queue)
                throw std::runtime_error("Metal queue allocation failed");
            group_width = pipeline.threadExecutionWidth;
            if (!group_width || group_width > pipeline.maxTotalThreadsPerThreadgroup)
                throw std::runtime_error("invalid Metal group width");
            name = "metal";
            device = gpu.name.UTF8String;
            runtime = [NSProcessInfo processInfo].operatingSystemVersionString.UTF8String;
        }
    }

    template <class Run>
    auto execute(unsigned n, unsigned nextId, size_t bytes, const void *src, size_t upload,
                 Run run) {
        @autoreleasepool {

            auto storage = [gpu newBufferWithLength:bytes options:MTLResourceStorageModeShared];
            if (!storage)
                throw std::runtime_error("Metal scratch allocation failed");
            meter.device_peak_bytes = std::max<uint64_t>(meter.device_peak_bytes, bytes);
            meter.uploaded_bytes += upload;
            memcpy(storage.contents, src, upload);
            return run([&](unsigned phase, unsigned count, unsigned offset, void *dst,
                           size_t bytes) {
                auto command = [queue commandBuffer];
                auto encoder = [command computeCommandEncoder];
                if (!encoder)
                    throw std::runtime_error("Metal command allocation failed");

                const uint32_t args[] = {n, phase, nextId, count};
                [encoder setComputePipelineState:pipeline];
                [encoder setBuffer:storage offset:0 atIndex:0];
                [encoder setBytes:args length:sizeof(args) atIndex:1];
                [encoder
                     dispatchThreadgroups:MTLSizeMake((count + group_width - 1) / group_width, 1, 1)
                    threadsPerThreadgroup:MTLSizeMake(group_width, 1, 1)];
                [encoder endEncoding];
                [command commit];
                [command waitUntilCompleted];
                if (command.status != MTLCommandBufferStatusCompleted)
                    throw std::runtime_error("Metal rewrite failed");
                meter.command(command.GPUStartTime, command.GPUEndTime);

                ++dispatches;
                meter.downloaded_bytes += dst ? bytes : 0;
                if (dst)
                    memcpy(dst, static_cast<const unsigned *>(storage.contents) + offset, bytes);
            });
        }
    }
    SparseBatch sparse(std::span<const Edge> input) override {
        auto batch = join(input);
        auto data = pack(input, batch);
        auto bytes = data.size() * sizeof(uint32_t);
        return execute(
            input.size(), batch.pairs.size() / 2, bytes, data.data(), bytes,
            [&](auto launch) { return resolve(std::move(batch), input.size(), bytes, launch); });
    }
    Batch apply(std::span<const Edge> input, bool grow, uint32_t nextId) override {
        return execute(input.size(), nextId, scratch_bytes(input.size(), grow), input.data(),
                       input.size_bytes(),
                       [&](auto launch) { return dispatch(input.size(), grow, launch); });
    }
};
} // namespace
std::unique_ptr<Backend> accelerator() { return std::make_unique<Metal>(); }
} // namespace biosphere::hypergraph
