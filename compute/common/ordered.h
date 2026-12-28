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

// choice is a snapshot of the smallest pending join at each endpoint.
// A mutual choice cannot overlap any other winner in this round.
HG_FN bool chosen(HG_PTR const unsigned *pairs, HG_PTR const unsigned *choice, unsigned m,
                  unsigned k) {
    return k < m && choice[pairs[2 * k]] == k && choice[pairs[2 * k + 1]] == k;
}

HG_FN void sparse_step(HG_PTR unsigned *data, unsigned n, unsigned phase, unsigned m, unsigned k) {
    HG_PTR unsigned *pairs = data + 8 * n;
    HG_PTR unsigned *marks = pairs + 2 * m;
    HG_PTR unsigned *choice = marks + m;
    HG_PTR unsigned *offsets = choice + n;
    HG_PTR unsigned *indices = offsets + n + 1;
    if (phase == 5) {
        unsigned i = pairs[2 * k], j = pairs[2 * k + 1];
        unsigned a = data[4 * i + 1], b = data[4 * i + 2], c = data[4 * i + 3], d = data[4 * j + 2],
                 e = data[4 * j + 3];
        marks[k] = b < d && a != b && a != c && a != d && a != e && b != c && b != e && c != d &&
                   c != e && d != e;
    } else if (phase == 6) {
        unsigned first = m;
        for (unsigned t = offsets[k]; t < offsets[k + 1]; ++t)
            if (marks[indices[t]] == 1) {
                first = indices[t];
                break;
            }
        choice[k] = first;
    } else if (phase == 7) {
        if (marks[k] != 1)
            return;
        if (chosen(pairs, choice, m, k))
            marks[k] = 2;
        else if (chosen(pairs, choice, m, choice[pairs[2 * k]]) ||
                 chosen(pairs, choice, m, choice[pairs[2 * k + 1]]))
            marks[k] = 3;
    } else {
        HG_PTR unsigned *out = data + 4 * n;
        for (unsigned t = 0; t < 4; ++t)
            out[4 * k + t] = data[4 * k + t];
        for (unsigned t = offsets[k]; t < offsets[k + 1]; ++t) {
            unsigned q = indices[t];
            if (marks[q] == 2) {
                unsigned other = pairs[2 * q] == k ? pairs[2 * q + 1] : pairs[2 * q];
                out[4 * k + 2] = data[4 * other + 2];
                break;
            }
        }
    }
}

HG_FN void ordered_step(HG_PTR unsigned *data, unsigned n, unsigned phase, unsigned nextId,
                        unsigned k) {
    if (phase >= 5) {
        sparse_step(data, n, phase, nextId, k);
        return;
    }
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
