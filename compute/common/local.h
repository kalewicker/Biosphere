// Shared by the scalar worker, CUDA, HIP and the embedded Metal source.
// Only host-validated programs with a total result on all 512 inputs reach here.
#if defined(__METAL_VERSION__)
#define LOCAL_FN inline
#define LOCAL_PROGRAM constant
#define LOCAL_INPUT device
#elif defined(__CUDACC__) || defined(__HIP__)
#define LOCAL_FN __device__ inline
#define LOCAL_PROGRAM
#define LOCAL_INPUT
#else
#define LOCAL_FN inline
#define LOCAL_PROGRAM
#define LOCAL_INPUT
#endif

struct Instruction {
    unsigned op, a, b, c;
};
struct Program {
    unsigned size;
    Instruction code[64];
};

LOCAL_FN unsigned local_eval(LOCAL_PROGRAM const Program &program, unsigned bits) {
    unsigned r[64];
    for (unsigned i = 0; i < program.size; ++i) {
        Instruction ins = program.code[i];
        unsigned value = 0;
        switch (ins.op) {
        case 0:
            value = ins.a;
            break;
        case 1:
            value = (bits >> ins.a) & 1u;
            break;
        case 2:
            for (unsigned j = 0; j < 9; ++j)
                if (j != 4)
                    value += (bits >> j) & 1u;
            break;
        case 3:
            value = r[ins.a] == r[ins.b];
            break;
        case 4:
            value = (r[ins.a] ^ ins.c) < (r[ins.b] ^ ins.c);
            break;
        case 5:
            value = r[ins.a] & r[ins.b];
            break;
        case 6:
            value = r[ins.a] | r[ins.b];
            break;
        case 7:
            value = !r[ins.a];
            break;
        case 8:
            value = r[ins.a] ? r[ins.b] : r[ins.c];
            break;
        case 9:
            value = r[ins.a] + r[ins.b];
            break;
        case 10:
            value = r[ins.a] - r[ins.b];
            break;
        case 11:
            value = r[ins.a] * r[ins.b];
            break;
        case 12: {
            unsigned x = r[ins.a], y = r[ins.b];
            unsigned q = ((x & ins.c) ? 0u - x : x) / ((y & ins.c) ? 0u - y : y);
            value = ((x ^ y) & ins.c) ? 0u - q : q;
            break;
        }
        case 13:
            value = (r[ins.a] ^ ins.c) < (r[ins.b] ^ ins.c) ? r[ins.a] : r[ins.b];
            break;
        case 14:
            value = (r[ins.a] ^ ins.c) > (r[ins.b] ^ ins.c) ? r[ins.a] : r[ins.b];
            break;
        case 15:
            value = (r[ins.a] & ins.c) ? 0u - r[ins.a] : r[ins.a];
            break;
        }
        r[i] = value;
    }
    return r[program.size - 1];
}

LOCAL_FN unsigned local_bits(LOCAL_INPUT const unsigned char *src, int w, int h, bool periodic,
                             int index) {
    unsigned bits = 0;
    for (int j = 0; j < 9; ++j) {
        int x = index % w + j % 3 - 1, y = index / w + j / 3 - 1;
        if (periodic) {
            x = (x + w) % w;
            y = (y + h) % h;
        } else if (x < 0 || y < 0 || x >= w || y >= h) {
            continue;
        }
        bits |= unsigned(src[y * w + x]) << j;
    }
    return bits;
}
#undef LOCAL_FN
#undef LOCAL_INPUT
#undef LOCAL_PROGRAM
