#include "compute/api/graph.hpp"
#include "graph_msl.hpp"
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <cstring>
#include <stdexcept>

namespace biosphere::graph {
void accelerate(Segments &s) {
    @autoreleasepool {
        auto device = MTLCreateSystemDefaultDevice();
        if (!device)
            throw std::runtime_error("no Metal device");
        NSError *error = nil;
        auto library = [device newLibraryWithSource:[NSString stringWithUTF8String:graph_source]
                                            options:nil
                                              error:&error];
        if (!library)
            throw std::runtime_error(error.localizedDescription.UTF8String);
        auto kernel = [library newFunctionWithName:@"graph_reduce"];
        if (!kernel)
            throw std::runtime_error("missing graph reduction kernel");
        auto pipeline = [device newComputePipelineStateWithFunction:kernel error:&error];
        if (!pipeline)
            throw std::runtime_error(error.localizedDescription.UTF8String);
        s.width = pipeline.threadExecutionWidth;
        if (!s.width || s.width > pipeline.maxTotalThreadsPerThreadgroup)
            throw std::runtime_error("invalid Metal group width");
        auto input = [device newBufferWithBytes:s.input.data()
                                        length:s.input.size() * sizeof(uint32_t)
                                       options:MTLResourceStorageModeShared];
        auto bytes = s.output.size() * sizeof(uint32_t);
        auto output = [device newBufferWithLength:bytes options:MTLResourceStorageModeShared];
        if (!input || !output)
            throw std::runtime_error("Metal graph allocation failed");
        auto queue = [device newCommandQueue];
        auto command = [queue commandBuffer];
        auto encoder = [command computeCommandEncoder];
        if (!encoder)
            throw std::runtime_error("Metal graph command unavailable");
        [encoder setComputePipelineState:pipeline];
        [encoder setBuffer:input offset:0 atIndex:0];
        [encoder setBuffer:output offset:0 atIndex:1];
        [encoder setBytes:&s.count length:sizeof(s.count) atIndex:2];
        [encoder dispatchThreadgroups:MTLSizeMake((s.count + s.width - 1) / s.width, 1, 1)
                threadsPerThreadgroup:MTLSizeMake(s.width, 1, 1)];
        [encoder endEncoding];
        [command commit];
        [command waitUntilCompleted];
        if (command.status != MTLCommandBufferStatusCompleted)
            throw std::runtime_error("Metal graph reduction failed");
        std::memcpy(s.output.data(), output.contents, bytes);
        s.backend = "metal";
        s.device = device.name.UTF8String;
        s.runtime = [NSProcessInfo processInfo].operatingSystemVersionString.UTF8String;
    }
}
} // namespace biosphere::graph
