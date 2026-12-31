// Immutable arena rows contain symbol, arity and eight child slots. Each
// pattern is a preorder sequence of (parent, child position, test) triples.
// Test 0 binds, 1..128 checks a symbol, 129+i compares with binding i.
#if defined(__METAL_VERSION__)
#define SY_ADDR device
#define SY_FN inline
#elif defined(__CUDACC__) || defined(__HIP__)
#define SY_ADDR
#define SY_FN __device__ inline
#else
#define SY_ADDR
#define SY_FN inline
#endif
SY_FN void symbolic_step(SY_ADDR unsigned *data, unsigned start, unsigned count, unsigned k) {
    if (k >= count)
        return;
    unsigned n = data[0], rules = data[1], stride = data[2];
    SY_ADDR const unsigned *arena = data + data[3];
    SY_ADDR unsigned *out = data + data[3] + 10*n + stride*k;
    SY_ADDR unsigned *refs = out + 2;
    unsigned failed = 0, winner = rules;
    for (unsigned r = 0; r < rules; ++r) {
        unsigned begin = data[4+r], end = data[5+r];
        bool ok = true;
        for (unsigned pos = begin; pos < end; pos += 3) {
            unsigned i = (pos - begin) / 3;
            unsigned id = start + k;
            if (i) {
                unsigned parent = refs[data[pos]];
                unsigned index = data[pos+1];
                if (index >= arena[10*parent+1]) {
                    ok = false;
                    failed += i+1;
                    break;
                }
                id = arena[10*parent+2+index];
            }
            refs[i] = id;
            unsigned test = data[pos+2];
            if ((test && test <= 128 && arena[10*id] != test) ||
                (test > 128 && id != refs[test-129])) {
                ok = false;
                failed += i+1;
                break;
            }
        }
        if (ok) {
            winner = r;
            break;
        }
    }
    out[0] = winner;
    out[1] = failed;
}
#undef SY_FN
#undef SY_ADDR
