#include <metal_stdlib>
using namespace metal;

#include "point_layout.h"

inline float2 solve(constant Params &p, float v, SegmentGPU s) {
    float drive = s.current - p.leak * (v - p.reversal);
    float dt = float(s.duration_us) * 0.001f / p.capacitance;
    float x = p.leak * dt;
    if (!isfinite(drive) || !isfinite(dt) || !isfinite(x)) {
        return float2(NAN, -1);
    }
    if (p.spiking && drive > 0 && s.current > p.leak * (p.threshold - p.reversal)) {
        float ratio = (p.threshold - v) / drive;
        float r = p.leak * ratio;
        // Evaluate -log(1-r)/r without subtractive loss near the ramp limit.
        float correction = r < 0.01f ? 1.0f + r * (0.5f + r * (1.0f/3.0f + r * 0.25f))
                                     : -log(1.0f - r) / r;
        float us = 1000.0f * p.capacitance * ratio * correction;
        if (r < 1.0f && us <= float(s.duration_us)) {
            return float2(p.reset, float(s.start_us) + us);
        }
    }
    float scale = x < 0.01f ? dt * (1.0f - x * (0.5f - x * (1.0f/6.0f - x / 24.0f)))
                            : (1.0f - exp(-x)) / p.leak;
    v += drive * scale;
    if (!isfinite(v)) return float2(NAN, -1);
    if (p.spiking && v >= p.threshold)
        v = nextafter(p.threshold, -INFINITY);
    return float2(v, -1.0f);
}

// One work item owns one complete membrane interval. The host commits only
// after checking every returned value, including the final partial group.
kernel void point_v1(constant Params &p [[buffer(0)]],
                     device const float *old_voltage [[buffer(1)]],
                     device const uint *offsets [[buffer(2)]],
                     device const SegmentGPU *segments [[buffer(3)]],
                     device float2 *next [[buffer(4)]],
                     uint i [[thread_position_in_grid]]) {
    if (i >= p.count) return;
    float v = old_voltage[i];
    float spike = -1.0f;
    for (uint j = offsets[i]; j < offsets[i + 1]; ++j) {
        SegmentGPU s = segments[j];
        float2 result = solve(p, v, s);
        v = result.x;
        spike = result.y;
        if (!isfinite(v) || spike >= 0) break;
    }
    next[i] = float2(v, spike);
}

// Read fields by name so a layout mismatch cannot hide behind a raw memcpy.
kernel void point_echo_v1(constant Params &p [[buffer(0)]],
                          device const SegmentGPU *in [[buffer(1)]],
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

// Each recipient owns all of its incoming traces, in ascending contact ID
// order. Appends below are telemetry only and never feed the simulation.
inline void fail_batch(device StatusGPU &status, uint bit) {
    atomic_fetch_or_explicit(&status.error, bit, memory_order_relaxed);
}

// Traces refer to the current boundary before either simultaneous event.
// The contact's target thread is the only writer of its learning state.
inline void update_contact(device const RuleGPU &r, device LearningGPU &x,
                           device const RewardGPU *rewards, bool pre, bool post,
                           uint now, uint step, device StatusGPU &status) {
    if (!r.rule || r.mask == FreezeState) return;
    if (r.mask == NoInduction) pre = post = false;
    float signal = 0;
    if (post) signal += x.pre * (1.0f + x.slow);
    if (pre) signal -= x.post;
    if (r.rule == RewardRule) {
        uint left = r.first, right = r.last;
        while (left < right) {
            uint mid = left + (right - left) / 2;
            if (rewards[mid].time < now) left = mid + 1;
            else right = mid;
        }
        x.credit += signal;
        signal = left < r.last && rewards[left].time == now ? x.credit * rewards[left].value : 0;
        x.credit *= exp(-float(step) / float(r.credit_tau));
    }
    if (r.mask != NoExpression) {
        float proposed = x.weight + signal * r.eta;
        if (!isfinite(proposed)) {
            fail_batch(status, 32);
            return;
        }
        x.weight = clamp(proposed, r.low, r.high);
        if (proposed != x.weight) ++x.clips;
    }
    float decay = exp(-float(step) / float(r.tau));
    x.pre = (x.pre + float(pre)) * decay;
    x.post = (x.post + float(post)) * decay;
    if (r.rule == TripletRule)
        x.slow = (x.slow + float(post)) * exp(-float(step) / float(r.slow_tau));
}

kernel void point_gather_v1(constant BatchArgs &a [[buffer(0)]],
                            device CellGPU *cells [[buffer(1)]],
                            device const CellRow *rows [[buffer(2)]],
                            device const SegmentGPU *pulses [[buffer(3)]],
                            device const uint *incoming [[buffer(4)]],
                            device const LinkGPU *links [[buffer(5)]],
                            device float *currents [[buffer(6)]],
                            device uint *ring [[buffer(7)]],
                            device StatusGPU &status [[buffer(8)]],
                            device LogGPU *events [[buffer(9)]],
                            device SampleGPU *samples [[buffer(10)]],
                            device const RuleGPU *rules [[buffer(11)]],
                            device LearningGPU *learning [[buffer(12)]],
                            device const RewardGPU *rewards [[buffer(13)]],
                            uint i [[thread_position_in_grid]]) {
    if (i >= a.model.count || atomic_load_explicit(&status.error, memory_order_relaxed)) return;
    CellGPU c = cells[i];
    CellRow row = rows[i];
    c.fired = 0;
    for (uint k = row.first_edge; k < row.last_edge; ++k) {
        uint j = incoming[k];
        LinkGPU link = links[j];
        uint bucket = link.base + (a.now / a.step) % (link.delay / a.step + 1);
        uint due = ring[bucket];
        bool pre = false;
        if (due) {
            if (due != a.now || j == a.retired) {
                fail_batch(status, 1);
                return;
            }
            ring[bucket] = 0;
            uint slot = atomic_fetch_add_explicit(&status.arrived, 1u, memory_order_relaxed);
            if (slot >= 32768) {
                fail_batch(status, 2);
                return;
            }
            events[32768 + slot] = LogGPU{a.now, j, -1.0f};
            pre = j != a.masked || due != a.mask_time;
            if (pre) {
                float gain = 1.0f;
                if (a.plastic)
                    gain = rules[j].mask == NoTransmission ? 0.0f : learning[j].weight;
                currents[j] += link.amplitude * gain;
            }
        }
        if (a.plastic && j != a.retired) {
            bool post = a.now > 0 && c.hold == a.now + a.refractory;
            update_contact(rules[j], learning[j], rewards, pre, post, a.now, a.step, status);
        }
    }
    uint end = a.now + a.step;
    float charge = 0;
    for (uint t = a.now; t < end;) {
        uint stop = end;
        float input = 0;
        for (uint j = row.first_pulse; j < row.last_pulse; ++j) {
            SegmentGPU pulse = pulses[j];
            uint finish = pulse.start_us + pulse.duration_us;
            if (pulse.start_us > t) stop = min(stop, pulse.start_us);
            else if (t < finish) {
                input += pulse.current;
                stop = min(stop, finish);
            }
        }
        for (uint k = row.first_edge; k < row.last_edge; ++k) {
            uint j = incoming[k];
            float x = float(stop - t) / float(links[j].tau);
            float decay = exp(-x);
            float mean = x < 0.01f ? 1.0f - x * (0.5f - x * (1.0f/6.0f - x / 24.0f))
                                   : (1.0f - decay) / x;
            input += currents[j] * mean;
            currents[j] *= decay;
        }
        charge += float(stop - t) * 0.001f * input;
        if (c.hold <= t) {
            float2 result = solve(a.model, c.voltage, SegmentGPU{input, t - a.now, stop - t});
            c.voltage = result.x;
            if (result.y >= 0) {
                uint slot = atomic_fetch_add_explicit(&status.emitted, 1u, memory_order_relaxed);
                if (slot >= 32768) {
                    fail_batch(status, 4);
                    return;
                }
                events[slot] = LogGPU{end, i, result.y};
                c.fired = 1;
                c.hold = end + a.refractory;
            }
        }
        t = stop;
    }
    if (!isfinite(c.voltage) || !isfinite(charge)) {
        fail_batch(status, 8);
        return;
    }
    if (c.hold <= end) c.hold = 0;
    cells[i] = c;
    if (row.monitor < a.monitors)
        samples[a.frame * a.monitors + row.monitor] = SampleGPU{c.voltage, charge, end};
}

// A fixed reservation per contact per epoch is sufficient because the solver
// emits at most once per cell per tick. A separate encoder orders this write
// after the receiver consumes the prior epoch in the same physical slot.
kernel void point_scatter_v1(constant BatchArgs &a [[buffer(0)]],
                             device const CellGPU *cells [[buffer(1)]],
                             device const LinkGPU *links [[buffer(5)]],
                             device uint *ring [[buffer(7)]],
                             device StatusGPU &status [[buffer(8)]],
                             uint j [[thread_position_in_grid]]) {
    if (j >= a.edges || j == a.retired || atomic_load_explicit(&status.error, memory_order_relaxed)) return;
    LinkGPU link = links[j];
    if (!cells[link.source].fired) return;
    uint due = a.now + a.step + link.delay;
    uint bucket = link.base + (due / a.step) % (link.delay / a.step + 1);
    uint slot = atomic_fetch_add_explicit(&status.reserved, 1u, memory_order_relaxed);
    if (slot >= 32768 || ring[bucket]) {
        fail_batch(status, 16);
        return;
    }
    ring[bucket] = due;
}
