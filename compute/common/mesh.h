// Each edge stores dx, dy, length, extension, two inverse masses and
// four endpoint corrections. CSR columns index correction pairs.
#if defined(__METAL_VERSION__)
#define MS_ADDR device
#define MS_FN inline
#elif defined(__CUDACC__) || defined(__HIP__)
#define MS_ADDR
#define MS_FN __device__ inline
#else
#define MS_ADDR
#define MS_FN inline
#endif
MS_FN void mesh_step(MS_ADDR float *p, unsigned n, unsigned m, unsigned phase, unsigned k) {
    if (!phase && k < m) {
        MS_ADDR float *edge = p + 10*k;
        float total = edge[4] + edge[5];
        if (total == 0)
            return;
        for (unsigned side = 0; side < 2; ++side) {
            float scale = edge[4+side] / total * (side ? -edge[3] : edge[3]);
            for (unsigned d = 0; d < 2; ++d)
                edge[6+2*side+d] = scale * (edge[d] / edge[2]);
        }
    } else if (phase && k < n) {
        MS_ADDR const float *offsets = p + 10*m;
        MS_ADDR float *result = p + 12*m + n + 1 + 4*k;
        for (unsigned d = 0; d < 2; ++d) {
            float sum = 0, residual = 0;
            for (unsigned i = (unsigned)offsets[k]; i < (unsigned)offsets[k+1]; ++i) {
                unsigned index = (unsigned)offsets[n+1+i];
                float term = p[index+d];
                float value = sum + term, b = value - sum;
                residual += (sum - (value - b)) + (term - b);
                sum = value;
            }
            result[d] = sum;
            result[2+d] = residual;
        }
    }
}
#undef MS_ADDR
#undef MS_FN
