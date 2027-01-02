// Plain 32-bit scalar layout shared by the Metal and Objective-C++ compilers.
#pragma once
#ifndef __METAL_VERSION__
#include <cstdint>
namespace biosphere::neural {
using uint = uint32_t;
#endif

struct Params {
    uint count, spiking;
    float leak, reversal, capacitance, threshold, reset;
};
struct SegmentGPU {
    float current;
    uint start_us, duration_us;
};
struct BatchArgs {
    Params model;
    uint now, step, refractory, edges, masked, mask_time, monitors, frame, retired, plastic;
};
enum RuleCode : uint { FixedRule, PairRule, TripletRule, RewardRule };
enum MaskCode : uint { OpenState, FreezeState, NoInduction, NoExpression, NoTransmission };
struct RuleGPU {
    uint rule, mask, tau, slow_tau, credit_tau, first, last;
    float low, high, eta;
};
struct LearningGPU {
    float weight, pre, post, slow, credit;
    uint clips;
};
struct RewardGPU {
    uint time;
    float value;
};
struct CellRow {
    uint first_pulse, last_pulse, first_edge, last_edge, monitor;
};
struct LinkGPU {
    uint source, delay, tau, base;
    float amplitude;
};
struct CellGPU {
    float voltage;
    uint hold, fired;
};
struct LogGPU {
    uint time, index;
    float offset;
};
struct SampleGPU {
    float voltage, charge;
    uint time;
};
#ifdef __METAL_VERSION__
struct StatusGPU {
    atomic_uint error, emitted, arrived, reserved;
};
#else
struct StatusGPU {
    uint error, emitted, arrived, reserved;
};
static_assert(sizeof(Params) == 28 && sizeof(SegmentGPU) == 12 && sizeof(BatchArgs) == 68);
static_assert(sizeof(RuleGPU) == 40 && sizeof(LearningGPU) == 24 && sizeof(RewardGPU) == 8);
static_assert(sizeof(CellRow) == 20 && sizeof(LinkGPU) == 20 && sizeof(CellGPU) == 12);
static_assert(sizeof(LogGPU) == 12 && sizeof(SampleGPU) == 12 && sizeof(StatusGPU) == 16);
} // namespace biosphere::neural
#endif
