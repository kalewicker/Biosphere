#include <biosphere.h>
#include <stddef.h>
#define ID "example.perimeter"

/* Count orthogonal live/dead interfaces once on a periodic grid. */
static int32_t observe(const BioView *v, uint64_t *value) {
    if (!v || !value || v->size < sizeof(*v) || !v->cells || v->width != 16 || v->height != 16 ||
        v->stride != 16)
        return BIO_INVALID;
    uint64_t count = 0;
    for (unsigned i = 0; i < 256; ++i) {
        count += v->cells[i] != v->cells[(i + 16) % 256];
        count += v->cells[i] != v->cells[(i / 16) * 16 + (i + 1) % 16];
    }
    *value = count;
    return BIO_OK;
}

int32_t bio_plugin_query(const BioHost *h, const BioPlugin **out) {
    static const BioPlugin plugin = {offsetof(BioPlugin, save),
                                     1,
                                     0,
                                     BIO_OBSERVER,
                                     ID,
                                     sizeof(ID) - 1,
                                     NULL,
                                     NULL,
                                     NULL,
                                     NULL,
                                     NULL,
                                     NULL,
                                     observe,
                                     NULL,
                                     NULL};
    if (!h || !out || h->size < sizeof(*h) || h->major != 1)
        return BIO_UNSUPPORTED;
    *out = &plugin;
    return BIO_OK;
}
