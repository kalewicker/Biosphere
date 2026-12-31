// One record per request. Sources occupy contiguous ranges, with ties already
// ordered by stable agent and request IDs. 8192 unsigned 63-bit requests fit
// in 76 bits. Use three 32-bit limbs, including room for the next prefix.
#if defined(__METAL_VERSION__)
#define AG_ADDR device
#define AG_FN inline
#elif defined(__CUDACC__) || defined(__HIP__)
#define AG_ADDR
#define AG_FN __device__ inline
#else
#define AG_ADDR
#define AG_FN inline
#endif

struct Units {
    unsigned lo, mid, hi;
};
AG_FN Units plus_units(Units a, Units b) {
    unsigned lo = a.lo + b.lo, mid = a.mid + b.mid, carry = lo < a.lo;
    return Units{lo, mid + carry, a.hi + b.hi + (mid < a.mid) + (mid + carry < mid)};
}
AG_FN Units minus_units(Units a, Units b) {
    unsigned borrow = a.lo < b.lo, mid = a.mid - b.mid;
    return Units{a.lo - b.lo, mid - borrow, a.hi - b.hi - (a.mid < b.mid) - (mid < borrow)};
}
AG_FN bool less_units(Units a, Units b) {
    if (a.hi != b.hi)
        return a.hi < b.hi;
    return a.mid != b.mid ? a.mid < b.mid : a.lo < b.lo;
}
AG_FN void agent_step(AG_ADDR unsigned *data, unsigned n, unsigned phase, unsigned k) {
    if (k >= n)
        return;
    AG_ADDR unsigned *p = data + 16 * k;
    Units stock{p[0], p[1], 0}, demand{p[2], p[3], p[4]};
    if (phase == 0) {
        Units q{p[5], p[6], 0}, r{0, 0, 0};
        if (less_units(stock, demand)) {
            // Divide stock * amount by demand without forming the product.
            // At each bit r' = 2*r + bit*stock < 3*demand.
            q = Units{0, 0, 0};
            for (int bit = 62; bit >= 0; --bit) {
                r = plus_units(r, r);
                if ((p[5 + bit / 32] >> (bit % 32)) & 1u)
                    r = plus_units(r, stock);
                q = plus_units(q, q);
                for (int i = 0; i < 2; ++i)
                    if (!less_units(r, demand)) {
                        r = minus_units(r, demand);
                        q = plus_units(q, Units{1, 0, 0});
                    }
            }
        }
        p[9] = q.lo;
        p[10] = q.mid;
        p[11] = r.lo;
        p[12] = r.mid;
        p[13] = r.hi;
    } else {
        Units grant{p[9], p[10], 0};
        if (less_units(stock, demand)) {
            Units residual = stock, r{p[11], p[12], p[13]};
            unsigned rank = 0;
            for (unsigned i = p[7]; i < p[8]; ++i) {
                AG_ADDR const unsigned *other = data + 16 * i;
                residual = minus_units(residual, Units{other[9], other[10], 0});
                Units t{other[11], other[12], other[13]};
                if (less_units(r, t) || (i < k && !less_units(t, r)))
                    ++rank;
            }
            if (rank < residual.lo)
                grant = plus_units(grant, Units{1, 0, 0});
        }
        p[14] = grant.lo;
        p[15] = grant.mid;
    }
}
#undef AG_FN
#undef AG_ADDR
