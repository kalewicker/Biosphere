// One lane owns a whole segment. No cross-lane updates or atomics. The
// one-based positional sum uses unsigned arithmetic modulo 2^32.
#if defined(__METAL_VERSION__)
#define GRAPH_ADDR device
#define GRAPH_FN inline
#elif defined(__CUDACC__) || defined(__HIP__)
#define GRAPH_ADDR
#define GRAPH_FN __device__ inline
#else
#define GRAPH_ADDR
#define GRAPH_FN inline
#endif
GRAPH_FN void graph_segment(GRAPH_ADDR const unsigned *input, GRAPH_ADDR unsigned *output,
                            unsigned segments, unsigned k) {
    if (k >= segments)
        return;
    unsigned degree = 0, ordered = 0;
    for (unsigned i = input[k]; i < input[k + 1]; ++i) {
        ++degree;
        ordered += degree * input[segments + 1 + i];
    }
    output[2 * k] = degree;
    output[2 * k + 1] = ordered;
}
#undef GRAPH_FN
#undef GRAPH_ADDR
