// Contact records occupy four words each. The second dispatch reads the
// signed incidence lists and force records from the completed first pass.
#if defined(__METAL_VERSION__)
#define P_ADDR device
#define P_FN inline
#define P_SQRT sqrt
#else
#define P_ADDR
#define P_FN __device__ inline
#define P_SQRT sqrtf
#endif
P_FN void particle_step(P_ADDR float *p, unsigned n, unsigned m, unsigned phase, unsigned k) {
    unsigned pair_base = 6 * m + n + 1;
    if (phase == 0) {
        if (k >= m)
            return;
        float x = p[4*k], y = p[4*k+1];
        float distance = P_SQRT(x*x + y*y);
        float force = p[4*k+3] * (distance - p[4*k+2]);
        p[pair_base+2*k] = force * (distance == 0 ? 1.0f : x / distance);
        p[pair_base+2*k+1] = force * (distance == 0 ? 0.0f : y / distance);
    } else if (k < n) {
        // TwoSum residuals preserve cancellation in symmetric neighborhoods.
        float x = 0, y = 0, low_x = 0, low_y = 0;
        unsigned end = (unsigned)p[4*m+k+1];
        for (unsigned i = (unsigned)p[4*m+k]; i < end; ++i) {
            int ref = (int)p[4*m+n+1+i];
            unsigned offset = pair_base + 2 * ((unsigned)(ref < 0 ? -ref : ref) - 1);
            float a = ref < 0 ? -p[offset] : p[offset];
            float b = ref < 0 ? -p[offset+1] : p[offset+1];
            float sx = x + a, sy = y + b;
            float ax = sx - x, by = sy - y;
            low_x += (x - (sx - ax)) + (a - ax);
            low_y += (y - (sy - by)) + (b - by);
            x = sx;
            y = sy;
        }
        unsigned result = pair_base + 2*m + 4*k;
        p[result] = x;
        p[result+1] = y;
        p[result+2] = low_x;
        p[result+3] = low_y;
    }
}
#undef P_ADDR
#undef P_FN
#undef P_SQRT
