#include "compute/api/vm.hpp"
#include "vm_msl.hpp"
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <cstring>
#include <stdexcept>

namespace biosphere::vm {
void accelerate(Batch &s) {
    @autoreleasepool {
        auto device = MTLCreateSystemDefaultDevice();
        if (!device)
            throw std::runtime_error("no Metal device");
        NSError *error = nil;
        auto library = [device newLibraryWithSource:[NSString stringWithUTF8String:vm_source]
                                            options:nil
                                              error:&error];
        if (!library)
            throw std::runtime_error(error.localizedDescription.UTF8String);
        auto kernel = [library newFunctionWithName:@"vm_execute"];
        if (!kernel)
            throw std::runtime_error("missing vm interpreter kernel");
        auto pipeline = [device newComputePipelineStateWithFunction:kernel error:&error];
        if (!pipeline)
            throw std::runtime_error(error.localizedDescription.UTF8String);
        s.width = pipeline.threadExecutionWidth;
        if (!s.width || s.width > pipeline.maxTotalThreadsPerThreadgroup)
            throw std::runtime_error("invalid Metal group width");
        s.backend = "metal";
        s.device = device.name.UTF8String;
        s.runtime = [NSProcessInfo processInfo].operatingSystemVersionString.UTF8String;
        if (s.data.empty())
            return;
        auto bytes = s.data.size() * sizeof(uint32_t);
        auto storage = [device newBufferWithBytes:s.data.data() length:bytes
                                          options:MTLResourceStorageModeShared];
        auto queue = [device newCommandQueue];
        auto command = [queue commandBuffer];
        if (!storage || !command)
            throw std::runtime_error("Metal vm allocation failed");
        unsigned n = s.count;
        auto encoder = [command computeCommandEncoder];
        if (!encoder)
            throw std::runtime_error("Metal vm encoder unavailable");

        [encoder setComputePipelineState:pipeline];
        [encoder setBuffer:storage offset:0 atIndex:0];
        [encoder setBytes:&n length:sizeof(n) atIndex:1];
        [encoder dispatchThreadgroups:MTLSizeMake((n+s.width-1)/s.width, 1, 1)
                threadsPerThreadgroup:MTLSizeMake(s.width, 1, 1)];
        [encoder endEncoding];
        [command commit];
        [command waitUntilCompleted];
        if (command.status != MTLCommandBufferStatusCompleted)
            throw std::runtime_error("Metal vm dispatch failed");
        std::memcpy(s.data.data(), storage.contents, bytes);
    }
}
} // namespace biosphere::vm
