// Each row is generation, degree and three ordered (slot, generation) pairs.
// During traversal the tail holds query handles, overwritten by resolved rows.
#if defined(__METAL_VERSION__)
#define RC_ADDR device
#define RC_FN inline
#elif defined(__CUDACC__) || defined(__HIP__)
#define RC_ADDR
#define RC_FN __device__ inline
#else
#define RC_ADDR
#define RC_FN inline
#endif
RC_FN void recursive_step(RC_ADDR unsigned *data, unsigned nodes, unsigned count,
                          unsigned generation, unsigned k) {
    if (k >= count)
        return;
    if (generation) {
        unsigned child = 2 * count + 1 + 2 * k;
        RC_ADDR unsigned *parent = data + 8 * (count + 1 + k);
        parent[1] = 3;
        parent[2] = parent[3] = 0;
        parent[4] = child;
        parent[6] = child + 1;
        parent[5] = parent[7] = generation;
        for (unsigned i = 0; i < 2; ++i) {
            RC_ADDR unsigned *row = data + 8 * (child + i);
            row[0] = generation;
            for (unsigned j = 1; j < 8; ++j)
                row[j] = 0;
        }
    } else {
        RC_ADDR unsigned *out = data + 8 * (nodes + k);
        unsigned slot = out[0], epoch = out[1];
        out[1] = 4; // Invalid degree signals a stale handle.
        if (slot >= nodes)
            return;
        RC_ADDR const unsigned *row = data + 8 * slot;
        if (row[0] != epoch || row[1] > 3)
            return;
        for (unsigned i = 0; i < 8; ++i)
            out[i] = row[i];
    }
}
#undef RC_FN
#undef RC_ADDR
