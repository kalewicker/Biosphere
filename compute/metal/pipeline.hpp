#pragma once
#include "compute/api/metal_session.hpp"
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdexcept>

namespace biosphere::metal {
struct Pipeline {
    id<MTLDevice> gpu;
    id<MTLLibrary> library;
    id<MTLComputePipelineState> kernel;
    id<MTLCommandQueue> queue;
};

// Each call site supplies one kernel and compile mode. The cached objects
// own no grid, dispatch counters, command buffers or simulation state.
enum class Kind { life, field, checked_field, rewrite };

template <Kind kind>
Pipeline acquire(const char *source, NSString *name, MTLCompileOptions *options) {
    static thread_local Pipeline saved{};
    if (preparing && saved.kernel) {
        reused = true;
        return saved;
    }
    Pipeline result{};
    auto device = MTLCreateSystemDefaultDevice();
    if (!device)
        throw std::runtime_error("no Metal device");
    result.gpu = device;
    NSError *error = nil;
    result.library = [device newLibraryWithSource:[NSString stringWithUTF8String:source]
                                          options:options error:&error];
    if (!result.library)
        throw std::runtime_error(error.localizedDescription.UTF8String);
    auto function = [result.library newFunctionWithName:name];
    if (!function)
        throw std::runtime_error("missing Metal kernel");
    result.kernel = [device newComputePipelineStateWithFunction:function error:&error];
    if (!result.kernel)
        throw std::runtime_error(error.localizedDescription.UTF8String);
    result.queue = [device newCommandQueue];
    if (!result.queue)
        throw std::runtime_error("Metal queue allocation failed");
    if (preparing)
        saved = result;
    return result;
}
} // namespace biosphere::metal
