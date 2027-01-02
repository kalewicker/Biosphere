#include <cstring>
#include "compute/api/field.hpp"
#include "field_msl.hpp"
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdexcept>

namespace biosphere::field {
namespace {
class Metal final : public Backend {
    Grid grid;
    id<MTLCommandQueue> queue;
    id<MTLComputePipelineState> pipeline;
    id<MTLBuffer> current, next, invalid;

  public:
    Metal(Grid g, std::span<const Cell> initial, bool checked = false) : grid(g) {
        @autoreleasepool {
            auto gpu = MTLCreateSystemDefaultDevice();
            if (!gpu)
                throw std::runtime_error("no Metal device");
            if (initial.size_bytes() > gpu.maxBufferLength)
                throw std::runtime_error("field exceeds maxBufferLength");
            MTLCompileOptions *options = [MTLCompileOptions new];
            if (@available(macOS 15.0, *))
                options.mathMode = MTLMathModeSafe;
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
            else
                options.fastMathEnabled = NO; // SDK compatibility for macOS before 15.
#pragma clang diagnostic pop
            NSError *error = nil;
            device_validation = checked;
            if (checked)
                options.preprocessorMacros = @{@"CHECK_FIELD": @1};
            auto lib = [gpu newLibraryWithSource:[NSString stringWithUTF8String:field_source]
                                         options:options
                                           error:&error];
            if (!lib)
                throw std::runtime_error(error.localizedDescription.UTF8String);
            auto kernel = [lib newFunctionWithName:@"gray_scott"];
            if (!kernel)
                throw std::runtime_error("missing Metal gray_scott");
            pipeline = [gpu newComputePipelineStateWithFunction:kernel error:&error];
            if (!pipeline)
                throw std::runtime_error(error.localizedDescription.UTF8String);
            queue = [gpu newCommandQueue];
            meter.device_peak_bytes = 2 * initial.size_bytes();
            meter.uploaded_bytes = initial.size_bytes();
            current = [gpu newBufferWithBytes:initial.data()
                                       length:initial.size_bytes()
                                      options:MTLResourceStorageModeShared];
            next = [gpu newBufferWithLength:initial.size_bytes()
                                    options:MTLResourceStorageModeShared];
            if (checked) {
                invalid = [gpu newBufferWithLength:sizeof(uint32_t) options:MTLResourceStorageModeShared];
                meter.device_peak_bytes += sizeof(uint32_t);
            }
            if (!queue || !current || !next || (checked && !invalid))
                throw std::runtime_error("Metal field allocation failed");
            group_width = pipeline.threadExecutionWidth;
            if (!group_width || group_width > pipeline.maxTotalThreadsPerThreadgroup)
                throw std::runtime_error("invalid Metal group width");
            name = "metal";
            device = gpu.name.UTF8String;
            runtime = [NSProcessInfo processInfo].operatingSystemVersionString.UTF8String;
        }
    }
    void replace(std::span<const Cell> cells) override {
        if (cells.size() != grid.size())
            throw std::invalid_argument("field exchange shape mismatch");
        meter.uploaded_bytes += cells.size_bytes();
        std::memcpy(current.contents, cells.data(), cells.size_bytes());
    }
    std::span<const Cell> step() override {
        @autoreleasepool {
            auto command = [queue commandBuffer];
            auto encoder = [command computeCommandEncoder];
            if (!encoder)
                throw std::runtime_error("Metal command allocation failed");
            const uint32_t shape[] = {grid.width, grid.height};
            [encoder setComputePipelineState:pipeline];
            [encoder setBuffer:current offset:0 atIndex:0];
            [encoder setBuffer:next offset:0 atIndex:1];
            [encoder setBytes:shape length:sizeof(shape) atIndex:2];
            [encoder setBytes:&grid.rates length:sizeof(Rates) atIndex:3];
            if (device_validation) {
                *static_cast<uint32_t *>(invalid.contents) = UINT32_MAX;
                [encoder setBuffer:invalid offset:0 atIndex:4];
            }
            [encoder dispatchThreadgroups:MTLSizeMake((grid.size() + group_width - 1) / group_width,
                                                      1, 1)
                    threadsPerThreadgroup:MTLSizeMake(group_width, 1, 1)];
            [encoder endEncoding];
            [command commit];
            [command waitUntilCompleted];
            if (command.status != MTLCommandBufferStatusCompleted)
                throw std::runtime_error("Metal gray_scott failed");
            meter.command(command.GPUStartTime, command.GPUEndTime);
            if (device_validation)
                first_invalid = *static_cast<const uint32_t *>(invalid.contents);
            auto old = current;
            current = next;
            next = old;
            ++completed;
            return {static_cast<const Cell *>(current.contents), static_cast<size_t>(grid.size())};
        }
    }
};
} // namespace
std::unique_ptr<Backend> accelerator(Grid g, std::span<const Cell> cells) {
    return std::make_unique<Metal>(g, cells);
}
std::unique_ptr<Backend> checked_metal(Grid g, std::span<const Cell> cells) {
    return std::make_unique<Metal>(g, cells, true);
}
} // namespace biosphere::field
