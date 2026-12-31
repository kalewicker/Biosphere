// Unit: begin, end, bias, input, gain, alpha, old, activation, modulation, drive, next.
// Edge: target, history index (-1 before eligibility), weight, plastic, trace, delta.
// A single eta word precedes the history ring. All indices are exact in FP32.
#if defined(__METAL_VERSION__)
#define NN_ADDR device
#define NN_FN inline
#define NN_TANH tanh
#elif defined(__CUDACC__) || defined(__HIP__)
#define NN_ADDR
#define NN_FN __device__ inline
#define NN_TANH tanhf
#else
#include <cmath>
#define NN_ADDR
#define NN_FN inline
#define NN_TANH std::tanh
#endif
NN_FN void neural_step(NN_ADDR float *p, unsigned n, unsigned m, unsigned phase, unsigned k) {
    NN_ADDR float *edges = p + 11 * n;
    NN_ADDR const float *history = edges + 6 * m + 1;
    if (!phase && k < n) {
        NN_ADDR float *u = p + 11 * k;
        float sum = u[2] + u[3], residual = 0;
        for (unsigned j = (unsigned)u[0]; j < (unsigned)u[1]; ++j) {
            NN_ADDR const float *e = edges + 6 * j;
            float signal = e[1] < 0 ? 0.0f : history[(unsigned)e[1]];
            float term = e[2] * signal;
            float total = sum + term, b = total - sum;
            residual += (sum - (total - b)) + (term - b);
            sum = total;
        }
        float drive = (sum + residual) * u[4];
        u[9] = drive;
        float active = u[7] == 0 ? drive : NN_TANH(drive);
        u[10] = (1.0f - u[5]) * u[6] + u[5] * active;
    } else if (phase && k < m) {
        NN_ADDR float *e = edges + 6 * k;
        if (e[3] == 0)
            return;
        NN_ADDR const float *u = p + 11 * (unsigned)e[0];
        float signal = e[1] < 0 ? 0.0f : history[(unsigned)e[1]];
        e[4] = signal * u[10];
        e[5] = edges[6 * m] * u[8] * e[4];
    }
}
#undef NN_ADDR
#undef NN_FN
#undef NN_TANH
