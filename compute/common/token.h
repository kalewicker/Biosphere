// Two header words (rules, stocks), four words per rule (leader, request,
// enabled, accepted), two per stock, then row-major consume/min/exclusive max.
#if defined(__METAL_VERSION__)
#define TK_ADDR device
#define TK_FN inline
using TokenCount = ulong;
#elif defined(__CUDACC__) || defined(__HIP__)
#define TK_ADDR
#define TK_FN __device__ inline
using TokenCount = unsigned long long;
#else
#define TK_ADDR
#define TK_FN inline
using TokenCount = unsigned long long;
#endif
TK_FN TokenCount token_count(TK_ADDR const unsigned *p) {
    return p[0] | (TokenCount(p[1]) << 32);
}
TK_FN void token_step(TK_ADDR unsigned *data, unsigned n, unsigned phase, unsigned k) {
    if (k >= n)
        return;
    unsigned m = data[1];
    TK_ADDR unsigned *rules = data + 2;
    TK_ADDR unsigned *stock = rules + 4 * n;
    TK_ADDR const unsigned *matrix = stock + 2 * m;
    if (!phase) {
        bool enabled = true;
        for (unsigned j = 0; j < m; ++j) {
            TK_ADDR const unsigned *p = matrix + 3 * (k * m + j);
            TokenCount v = token_count(stock + 2 * j);
            if (v < p[0] || v < p[1] || (p[2] && v >= p[2]))
                enabled = false;
        }
        rules[4 * k + 2] = enabled;
        return;
    }
    // One writer per connected component of gross consumption. Predicate
    // dependencies never read the mutable stock in this dispatch.
    if (rules[4 * k] != k)
        return;
    for (unsigned i = k; i < n; ++i) {
        TK_ADDR unsigned *r = rules + 4 * i;
        if (r[0] != k || !r[2])
            continue;
        unsigned copies = r[1];
        TK_ADDR const unsigned *row = matrix + 3 * i * m;
        for (unsigned j = 0; j < m && copies; ++j) {
            unsigned cost = row[3 * j];
            if (!cost)
                continue;
            TokenCount available = token_count(stock + 2 * j);
            if (TokenCount(cost) * copies > available) {
                unsigned fit = 0;
                for (int bit = 30; bit >= 0; --bit) {
                    unsigned trial = fit | (1u << bit);
                    if (TokenCount(cost) * trial <= available)
                        fit = trial;
                }
                copies = fit;
            }
        }
        r[3] = copies;
        for (unsigned j = 0; j < m; ++j) {
            unsigned cost = row[3 * j];
            if (!cost)
                continue;
            TK_ADDR unsigned *p = stock + 2 * j;
            TokenCount left = token_count(p) - TokenCount(cost) * copies;
            p[0] = unsigned(left);
            p[1] = unsigned(left >> 32);
        }
    }
}
#undef TK_ADDR
#undef TK_FN
