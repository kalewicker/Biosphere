#include <metal_stdlib>
using namespace metal;

struct Params {
    uint count, spiking;
    float leak, reversal, capacitance, threshold, reset;
};
struct Segment {
    float current;
    uint start_us, duration_us;
};

// One work item owns one complete membrane interval. The host commits only
// after checking every returned value, including the final partial group.
kernel void point_v1(constant Params &p [[buffer(0)]],
                     device const float *old_voltage [[buffer(1)]],
                     device const uint *offsets [[buffer(2)]],
                     device const Segment *segments [[buffer(3)]],
                     device float2 *next [[buffer(4)]],
                     uint i [[thread_position_in_grid]]) {
    if (i >= p.count) return;
    float v = old_voltage[i];
    float spike = -1.0f;
    for (uint j = offsets[i]; j < offsets[i + 1]; ++j) {
        Segment s = segments[j];
        float drive = s.current - p.leak * (v - p.reversal);
        float dt = float(s.duration_us) * 0.001f / p.capacitance;
        float x = p.leak * dt;
        if (!isfinite(drive) || !isfinite(dt) || !isfinite(x)) {
            v = NAN;
            break;
        }
        if (p.spiking && drive > 0 && s.current > p.leak * (p.threshold - p.reversal)) {
            float ratio = (p.threshold - v) / drive;
            float r = p.leak * ratio;
            // Evaluate -log(1-r)/r without subtractive loss near the ramp limit.
            float correction = r < 0.01f ? 1.0f + r * (0.5f + r * (1.0f/3.0f + r * 0.25f))
                                         : -log(1.0f - r) / r;
            float us = 1000.0f * p.capacitance * ratio * correction;
            if (r < 1.0f && us <= float(s.duration_us)) {
                spike = float(s.start_us) + us;
                v = p.reset;
                break;
            }
        }
        float scale = x < 0.01f ? dt * (1.0f - x * (0.5f - x * (1.0f/6.0f - x / 24.0f)))
                                : (1.0f - exp(-x)) / p.leak;
        v += drive * scale;
        if (!isfinite(v)) break;
        if (p.spiking && v >= p.threshold)
            v = nextafter(p.threshold, -INFINITY);
    }
    next[i] = float2(v, spike);
}

// Read fields by name so a layout mismatch cannot hide behind a raw memcpy.
kernel void point_echo_v1(constant Params &p [[buffer(0)]],
                          device const Segment *in [[buffer(1)]],
                          device uint *out [[buffer(2)]],
                          uint i [[thread_position_in_grid]]) {
    if (i >= p.count) return;
    uint j = 10 * i;
    out[j] = p.count;
    out[j+1] = p.spiking;
    out[j+2] = as_type<uint>(p.leak);
    out[j+3] = as_type<uint>(p.reversal);
    out[j+4] = as_type<uint>(p.capacitance);
    out[j+5] = as_type<uint>(p.threshold);
    out[j+6] = as_type<uint>(p.reset);
    out[j+7] = as_type<uint>(in[i].current);
    out[j+8] = in[i].start_us;
    out[j+9] = in[i].duration_us;
}
