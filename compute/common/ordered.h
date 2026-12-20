// Sorted edge rows (id,a,b,c), separate output, then two n*n rank tables.
// Dispatch boundaries separate reads of one table from writes to the other.
#ifdef __METAL_VERSION__
#define HG_PTR device
#define HG_FN inline
#else
#define HG_PTR
#define HG_FN __device__ inline
#endif

HG_FN bool incident(HG_PTR const unsigned *table, unsigned n, unsigned i, unsigned limit,
                    unsigned mark) {
    for (unsigned t = 0; t < n; ++t) {
        unsigned row = i * n + t, col = t * n + i;
        if ((row < limit && table[row] == mark) || (col < limit && table[col] == mark))
            return true;
    }
    return false;
}

HG_FN void ordered_step(HG_PTR unsigned *data, unsigned n, unsigned phase, unsigned nextId,
                        unsigned k) {
    HG_PTR unsigned *out = data + 4 * n;
    if (phase == 4) {
        out[4 * k] = nextId + k;
        for (unsigned t = 1; t < 4; ++t)
            out[4 * k + t] = data[4 * (k / 2) + t];
        return;
    }
    HG_PTR unsigned *ranks = data + 12 * n;
    HG_PTR unsigned *claims = ranks + n * n;
    if (phase == 3) {
        for (unsigned t = 0; t < 4; ++t)
            out[4 * k + t] = data[4 * k + t];
        for (unsigned t = 0; t < n; ++t)
            if (ranks[k * n + t] == 2 || ranks[t * n + k] == 2)
                out[4 * k + 2] = data[4 * t + 2];
        return;
    }
    unsigned i = k / n, j = k % n;
    if (phase == 0) {
        unsigned a = data[4 * i + 1], b = data[4 * i + 2], c = data[4 * i + 3], d = data[4 * j + 2],
                 e = data[4 * j + 3];
        ranks[k] = c == data[4 * j + 1] && b < d && a != b && a != c && a != d && a != e &&
                   b != c && b != e && c != d && c != e && d != e;
    } else if (phase == 1) {
        // A pending pair wins only when both endpoints prefer it.
        claims[k] = ranks[k] == 1 && !incident(ranks, n, i, k, 1) && !incident(ranks, n, j, k, 1)
                        ? 4
                        : ranks[k];
    } else {
        unsigned m = claims[k];
        if (m == 4)
            m = 2;
        else if (m == 1 && (incident(claims, n, i, n * n, 4) || incident(claims, n, j, n * n, 4)))
            m = 3;
        ranks[k] = m;
    }
}
#undef HG_FN
#undef HG_PTR
