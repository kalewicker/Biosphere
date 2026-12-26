// Included by C++/CUDA/HIP and embedded into the Metal library source.
// Unit spacing and time step, periodic orthogonal stencil. Read only the old grid.
#ifdef __METAL_VERSION__
struct Cell {
    float u, v;
};
struct Rates {
    float du, dv, feed, kill;
};
#define FIELD_SOURCE device
#else
#define FIELD_SOURCE
#endif
#if defined(__CUDACC__) || defined(__HIP__)
__device__
#endif
    inline Cell
    update_field(FIELD_SOURCE const Cell *data, unsigned i, unsigned w, unsigned h, Rates rates) {
#ifdef BIOSPHERE_TRACE
    trace::Reads<Cell> src{data};
#else
    FIELD_SOURCE const Cell *src = data;
#endif
    const unsigned x = i % w, y = i / w;
    const Cell c = src[i];
    const Cell l = src[y * w + (x + w - 1) % w], r = src[y * w + (x + 1) % w];
    const Cell t = src[((y + h - 1) % h) * w + x], b = src[((y + 1) % h) * w + x];
    const float du = l.u + r.u + t.u + b.u - 4.0f * c.u;
    const float dv = l.v + r.v + t.v + b.v - 4.0f * c.v;
    const float reaction = c.u * c.v * c.v;
    return {c.u + rates.du * du - reaction + rates.feed * (1.0f - c.u),
            c.v + rates.dv * dv + reaction - (rates.feed + rates.kill) * c.v};
}
#undef FIELD_SOURCE
