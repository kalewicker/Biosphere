#include "probe.hpp"
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <cstring>

static void dispatch(probe::Words &data, probe::json &receipt) {
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (!device) {
        receipt["status"] = "unavailable";
        throw std::runtime_error("no Metal device");
    }
    receipt["device"] = device.name.UTF8String;
    receipt["registry_id"] = device.registryID;
    for (int family = 10; family >= 1; --family) {
        if ([device supportsFamily:static_cast<MTLGPUFamily>(1000 + family)]) {
            receipt["architecture"] = "Apple" + std::to_string(family);
            break;
        }
    }
    receipt["sdk"] = __MAC_OS_X_VERSION_MAX_ALLOWED;
    receipt["compiler"] = __clang_version__;
    receipt["os"] = [NSProcessInfo processInfo].operatingSystemVersionString.UTF8String;
    NSString *source =
        @"#include <metal_stdlib>\n"
         "using namespace metal;\n"
         "kernel void affine(device uint *v [[buffer(0)]], constant uint &n [[buffer(1)]],"
         " uint i [[thread_position_in_grid]]) { if (i<n) v[i]=3u*v[i]+7u; }";
    NSError *error = nil;
    id<MTLLibrary> library = [device newLibraryWithSource:source options:nil error:&error];
    if (!library)
        throw std::runtime_error(error.localizedDescription.UTF8String);
    id<MTLFunction> function = [library newFunctionWithName:@"affine"];
    if (!function)
        throw std::runtime_error("missing affine kernel");
    auto pipeline = [device newComputePipelineStateWithFunction:function error:&error];
    if (!pipeline)
        throw std::runtime_error(error.localizedDescription.UTF8String);
    auto buffer = [device newBufferWithBytes:data.data()
                                      length:sizeof(data)
                                     options:MTLResourceStorageModeShared];
    auto queue = [device newCommandQueue];
    auto command = [queue commandBuffer];
    auto encoder = [command computeCommandEncoder];
    if (!buffer || !encoder)
        throw std::runtime_error("Metal allocation failed");
    [encoder setComputePipelineState:pipeline];
    [encoder setBuffer:buffer offset:0 atIndex:0];
    [encoder setBytes:&probe::count length:sizeof(probe::count) atIndex:1];
    [encoder dispatchThreadgroups:MTLSizeMake(probe::groups, 1, 1)
            threadsPerThreadgroup:MTLSizeMake(probe::width, 1, 1)];
    [encoder endEncoding];
    [command commit];
    [command waitUntilCompleted];
    if (command.status != MTLCommandBufferStatusCompleted)
        throw std::runtime_error("Metal dispatch failed");
    std::memcpy(data.data(), buffer.contents, sizeof(data));
}
int main() {
    @autoreleasepool {
        return probe::run("metal", dispatch);
    }
}
