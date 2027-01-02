#include "compute/api/point.hpp"
#include "engines/neural/circuit.hpp"
#include "point_ops.hpp"
#include "point_layout.h"
#include <algorithm>
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <chrono>
#include <cmath>
#include <iostream>
#include <limits>

namespace biosphere::neural {
namespace {
using Parameters = Params;
using Drive = SegmentGPU;
struct Output {
    float voltage, spike;
};
static_assert(sizeof(Parameters) == 28 && sizeof(Drive) == 12 && sizeof(Output) == 8);

float narrow(double x) {
    if (!std::isfinite(x) || std::abs(x) > std::numeric_limits<float>::max() ||
        (x != 0 && std::abs(x) < std::numeric_limits<float>::min()))
        throw std::invalid_argument("point value outside normal FP32 range");
    return float(x);
}

class PointMetal final : public PointProvider {
    id<MTLDevice> device;
    id<MTLLibrary> library;
    id<MTLCommandQueue> queue;
    id<MTLComputePipelineState> pipeline, echo_pipeline;
    unsigned probes = 0;
    id<MTLBuffer> old, indices, drives, output;
    size_t width, groups = 0, submits = 0, uploads = 0, downloads = 0, peak = 0;
    uint64_t elapsed = 0;
    double gpu_seconds = 0;
    bool timestamps = true;

    void record_time(id<MTLCommandBuffer> command) {
        double start = command.GPUStartTime, end = command.GPUEndTime;
        if (!(start > 0 && end >= start))
            timestamps = false;
        else
            gpu_seconds += end - start;
    }
    std::string library_hash;

    id<MTLBuffer> reserve(id<MTLBuffer> buffer, size_t bytes) {
        if (buffer && buffer.length >= bytes)
            return buffer;
        auto next = [device newBufferWithLength:bytes options:MTLResourceStorageModeShared];
        if (!next)
            throw std::runtime_error("point Metal allocation failed");
        return next;
    }

  public:
    explicit PointMetal(const fs::path &file) {
        library_hash = file_digest(file);
        device = MTLCreateSystemDefaultDevice();
        if (!device)
            throw std::runtime_error("no Metal device");
        NSError *error = nil;
        NSURL *url = [NSURL fileURLWithPath:[NSString stringWithUTF8String:file.c_str()]];
        library = [device newLibraryWithURL:url error:&error];
        if (!library)
            throw std::runtime_error(error.localizedDescription.UTF8String);
        auto function = [library newFunctionWithName:[NSString stringWithUTF8String:point_kernel]];
        if (!function)
            throw std::runtime_error("missing point_v1 kernel");
        pipeline = [device newComputePipelineStateWithFunction:function error:&error];
        if (!pipeline)
            throw std::runtime_error(error.localizedDescription.UTF8String);
        auto echo_function = [library newFunctionWithName:[NSString stringWithUTF8String:layout_kernel]];
        if (!echo_function)
            throw std::runtime_error("missing point_echo_v1 kernel");
        echo_pipeline = [device newComputePipelineStateWithFunction:echo_function error:&error];
        if (!echo_pipeline || !echo_pipeline.threadExecutionWidth ||
            echo_pipeline.threadExecutionWidth > echo_pipeline.maxTotalThreadsPerThreadgroup)
            throw std::runtime_error("invalid point echo pipeline");
        queue = [device newCommandQueue];
        width = pipeline.threadExecutionWidth;
        if (!queue || !width || width > pipeline.maxTotalThreadsPerThreadgroup)
            throw std::runtime_error("invalid point pipeline width or queue");
    }

    static constexpr size_t prefix = 256;
    static constexpr size_t capacity = 4099;
    void echo(size_t n, uint32_t generation) {
        if (n > capacity)
            throw std::out_of_range("point probe capacity exceeded");
        if (!n)
            return;
        Parameters args{uint32_t(n), generation, -0.25f, 17.5f, 2.125f, -65.0f, 0.0f};
        const size_t bytes = n * 10 * sizeof(uint32_t) + 2 * prefix;
        auto src = reserve(nil, n * sizeof(Drive) + 2 * prefix);
        auto dst = reserve(nil, bytes);
        auto input = reinterpret_cast<Drive *>(static_cast<char *>(src.contents) + prefix);
        std::vector<uint32_t> expected(bytes / sizeof(uint32_t), 0xa5a5a5a5u);
        std::memset(dst.contents, 0xa5, bytes);
        for (uint32_t i = 0; i < n; ++i) {
            input[i] = {float(i) - 7.25f, i, generation ^ i};
            auto row = expected.data() + prefix / sizeof(uint32_t) + 10 * i;
            std::memcpy(row, &args, sizeof(args));
            std::memcpy(row + 7, &input[i], sizeof(Drive));
        }
        auto command = [queue commandBuffer];
        auto encoder = [command computeCommandEncoder];
        if (!encoder)
            throw std::runtime_error("point probe encoder unavailable");
        [encoder setComputePipelineState:echo_pipeline];
        [encoder setBytes:&args length:sizeof(args) atIndex:0];
        [encoder setBuffer:src offset:prefix atIndex:1];
        [encoder setBuffer:dst offset:prefix atIndex:2];
        size_t w = echo_pipeline.threadExecutionWidth;
        [encoder dispatchThreadgroups:MTLSizeMake((n + w - 1) / w, 1, 1)
                threadsPerThreadgroup:MTLSizeMake(w, 1, 1)];
        [encoder endEncoding];
        [command commit];
        [command waitUntilCompleted];
        if (command.status != MTLCommandBufferStatusCompleted ||
            std::memcmp(dst.contents, expected.data(), bytes))
            throw std::runtime_error("point layout, generation or guard mismatch");
        ++probes;
    }

    Json probe() {
        Json lengths = Json::array();
        for (unsigned n : {0, 1, 31, 32, 33, 127, 257, 4099}) {
            echo(n, 0x81000000u + n);
            lengths.push_back(n);
        }
        try {
            echo(capacity + 1, 0);
            throw std::runtime_error("probe failed to reject excess length");
        } catch (const std::out_of_range &) {
        }
        auto host = [NSProcessInfo processInfo];
        Json counters = Json::array(), families = Json::array();
        for (id<MTLCounterSet> set in device.counterSets)
            for (id<MTLCounter> counter in set.counters)
                counters.push_back(counter.name.UTF8String);
        for (int i = 1; i <= 10; ++i)
            if ([device supportsFamily:static_cast<MTLGPUFamily>(1000 + i)])
                families.push_back("Apple" + std::to_string(i));
        Json low_power = nullptr;
        if (@available(macOS 12.0, *))
            low_power = bool(host.lowPowerModeEnabled);
        return {{"device", device.name.UTF8String}, {"families", families},
                {"os", host.operatingSystemVersionString.UTF8String}, {"sdk", __MAC_OS_X_VERSION_MAX_ALLOWED},
                {"host_compiler", __clang_version__}, {"shader_compiler", shader_compiler}, {"thermal_state", int(host.thermalState)},
                {"low_power_mode", low_power}, {"memory", host.physicalMemory},
                {"recommended_working_set", device.recommendedMaxWorkingSetSize},
                {"max_buffer_length", device.maxBufferLength}, {"counters", counters},
                {point_kernel, {{"width", width}, {"max_threads", pipeline.maxTotalThreadsPerThreadgroup}}},
                {layout_kernel, {{"width", echo_pipeline.threadExecutionWidth},
                                   {"max_threads", echo_pipeline.maxTotalThreadsPerThreadgroup}}},
                {"offset_bytes", prefix}, {"lengths", lengths}, {"dispatches", probes},
                {"rejected_length", capacity + 1}, {"fallback", false},
                {"math", "-fno-fast-math -ffp-contract=off"}, {"library_sha256", library_hash}};
    }

    void advance(const PointParameters &p, std::span<const uint32_t> offsets,
                 std::span<const Segment> segments, std::span<double> voltage,
                 std::span<double> crossing) override {
        @autoreleasepool {
            if (!probes)
                echo(1, 0x81000001u);
            auto start = std::chrono::steady_clock::now();
            auto n = voltage.size();
            Parameters args{uint32_t(n), uint32_t(p.spiking), narrow(p.leak), narrow(p.reversal),
                            narrow(p.capacitance), narrow(p.threshold), narrow(p.reset)};
            if (p.spiking && args.reset >= args.threshold)
                throw std::invalid_argument("FP32 reset reaches threshold");
            old = reserve(old, n * sizeof(float));
            indices = reserve(indices, offsets.size_bytes());
            drives = reserve(drives, std::max(size_t(1), segments.size()) * sizeof(Drive));
            output = reserve(output, n * sizeof(Output));
            peak = old.length + indices.length + drives.length + output.length;
            auto v = static_cast<float *>(old.contents);
            for (size_t i = 0; i < n; ++i) {
                v[i] = narrow(voltage[i]);
                if (p.spiking && v[i] >= args.threshold)
                    throw std::invalid_argument("FP32 state reaches threshold on conversion");
            }
            std::memcpy(indices.contents, offsets.data(), offsets.size_bytes());
            auto data = static_cast<Drive *>(drives.contents);
            for (size_t j = 0; j < segments.size(); ++j)
                data[j] = {narrow(segments[j].current), segments[j].start_us, segments[j].duration_us};
            uploads += sizeof(args) + n * sizeof(float) + offsets.size_bytes() + segments.size() * sizeof(Drive);
            auto command = [queue commandBuffer];
            auto encoder = [command computeCommandEncoder];
            if (!encoder)
                throw std::runtime_error("point encoder unavailable");
            [encoder setComputePipelineState:pipeline];
            [encoder setBytes:&args length:sizeof(args) atIndex:0];
            [encoder setBuffer:old offset:0 atIndex:1];
            [encoder setBuffer:indices offset:0 atIndex:2];
            [encoder setBuffer:drives offset:0 atIndex:3];
            [encoder setBuffer:output offset:0 atIndex:4];
            groups = (n + width - 1) / width;
            [encoder dispatchThreadgroups:MTLSizeMake(groups, 1, 1)
                    threadsPerThreadgroup:MTLSizeMake(width, 1, 1)];
            [encoder endEncoding];
            [command commit];
            [command waitUntilCompleted];
            if (command.status != MTLCommandBufferStatusCompleted)
                throw std::runtime_error("point dispatch failed");
            record_time(command);
            ++submits;
            auto result = static_cast<const Output *>(output.contents);
            for (size_t i = 0; i < n; ++i) {
                voltage[i] = narrow(result[i].voltage);
                crossing[i] = narrow(result[i].spike);
                if (crossing[i] >= 0)
                    voltage[i] = p.reset;
            }
            downloads += n * sizeof(Output);
            elapsed += std::chrono::duration_cast<std::chrono::nanoseconds>(
                std::chrono::steady_clock::now() - start).count();
        }
    }
    BatchResult batch(PointBatch &state) override;
    Json placement() const override {
        return {{"backend", "metal"}, {"device", device.name.UTF8String}, {"kernel", point_kernel},
                {"role", "membrane"}, {"host_operations", {"schedule", "current", "queue", "trace"}},
                {"fallback", false}, {"precision", "fp32"}, {"dispatches", submits},
                {"layout_dispatches", probes}, {"command_buffers", submits + probes}, {"groups_per_dispatch", groups}, {"width", width},
                {"max_threads", pipeline.maxTotalThreadsPerThreadgroup}, {"peak_buffer_bytes", peak},
                {"gpu_seconds", timestamps ? Json(gpu_seconds) : Json(nullptr)},
                {"host_write_bytes", uploads}, {"host_read_bytes", downloads}, {"elapsed_ns", elapsed},
                {"library_sha256", library_hash}, {"math", "-fno-fast-math -ffp-contract=off"}};
    }
};
#include "point_batch.inc"
} // namespace
} // namespace biosphere::neural

int main(int argc, char **argv) {
    using namespace biosphere;
    @autoreleasepool {
        try {
            if (argc != 2 && argc != 3)
                throw std::invalid_argument("expected point request and optional previous result");
            if (argc == 2 && std::string_view(argv[1]) == "--probe") {
                neural::PointMetal provider(fs::canonical(argv[0]).parent_path() / "point.metallib");
                std::cout << provider.probe().dump() << '\n';
                return 0;
            }
            auto request = parse_json(read(argv[1], 32 * 1024 * 1024));
            if (request.at("kind") != "neuro.circuit.v1" || request.at("precision") != "fp32")
                throw std::invalid_argument("Metal point request requires fp32");
            Json previous;
            if (argc == 3) {
                previous = parse_json(read(argv[2], 64 * 1024 * 1024));
                if (!previous.is_object())
                    throw std::invalid_argument("expected previous point result");
            }
            neural::PointMetal provider(fs::canonical(argv[0]).parent_path() / "point.metallib");
            std::cout << neural::circuit(request, previous, &provider).dump() << '\n';
            return 0;
        } catch (const std::exception &error) {
            std::cerr << "point: " << error.what() << '\n';
            return 2;
        }
    }
}
