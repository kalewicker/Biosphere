#include "step.h"
#include <biosphere.h>
#include <string.h>
#include <stdatomic.h>
#define ID "example.torus"
typedef struct {
    BioRule rule;
    BioSnapshot state;
    int borrowed;
    BioLease lease;
} World;

static int32_t validate(const BioRule *r) {
    if (!r || r->size < sizeof(*r) || r->birth > 511 || r->survival > 511 || !r->stop ||
        r->stop > 24)
        return BIO_INVALID;
    for (unsigned i = 0; i < 256; ++i)
        if (r->initial[i] > 1)
            return BIO_INVALID;
    return BIO_OK;
}

static int32_t create(const BioHost *host, const BioRule *rule, void **out) {
    if (!host || host->size < sizeof(*host) || host->major != BIO_MAJOR ||
        !host->allocate || !host->deallocate || !out || validate(rule))
        return BIO_INVALID;
    World *w = host->allocate(sizeof(World));
    if (!w)
        return BIO_NOMEM;
    w->rule = *rule;
    w->state.size = sizeof(w->state);
    w->state.tick = 0;
    memcpy(w->state.cells, rule->initial, 256);
    w->borrowed = 0;
    w->lease = 0;
    *out = w;
    return BIO_OK;
}

static int32_t advance(void *ptr, uint32_t until, uint32_t budget) {
    World *w = ptr;
    if (w->borrowed)
        return BIO_BUSY;
    if (until < w->state.tick || until > w->rule.stop)
        return BIO_INVALID;
    if (until - w->state.tick > budget)
        return BIO_BUDGET;
    while (w->state.tick < until) {
        step(&w->rule, w->state.cells);
        ++w->state.tick;
    }
    return BIO_OK;
}

static int32_t acquire(void *ptr, BioView *view) {
    World *w = ptr;
    if (w->borrowed)
        return BIO_BUSY;
    if (!view || view->size < sizeof(*view))
        return BIO_INVALID;
    *view = (BioView){sizeof(*view), 16, 16, 16, w->state.tick, w->state.cells};
    w->borrowed = 1;
    return BIO_OK;
}
static int32_t release(void *ptr) {
    World *w = ptr;
    if (!w->borrowed || w->lease)
        return BIO_INVALID;
    w->borrowed = 0;
    return BIO_OK;
}
static void destroy(const BioHost *host, void *ptr) { host->deallocate(ptr); }
static int32_t save(void *ptr, BioSnapshot *s) {
    World *w = ptr;
    if (w->borrowed)
        return BIO_BUSY;
    if (!s || s->size < sizeof(*s))
        return BIO_INVALID;
    *s = w->state;
    return BIO_OK;
}
static int32_t restore(void *ptr, const BioSnapshot *s) {
    World *w = ptr;
    if (w->borrowed)
        return BIO_BUSY;
    if (!s || s->size < sizeof(*s) || s->tick > w->rule.stop)
        return BIO_INVALID;
    for (unsigned i = 0; i < 256; ++i)
        if (s->cells[i] > 1)
            return BIO_INVALID;
    w->state = *s;
    return BIO_OK;
}
/* A module-wide sequence prevents token reuse across instances, including
 * when the allocator recycles an address. Exhaustion never wraps to zero. */
static _Atomic(BioLease) issued = 0;

static int32_t begin_read(void *ptr, BioLease *out) {
    World *w = ptr;
    if (!w || !out)
        return BIO_INVALID;
    if (w->borrowed)
        return BIO_BUSY;
    BioLease previous = atomic_load(&issued);
    do {
        if (previous == UINT64_MAX)
            return BIO_BUDGET;
    } while (!atomic_compare_exchange_weak(&issued, &previous, previous + 1));
    w->borrowed = 1;
    *out = w->lease = previous + 1;
    return BIO_OK;
}

static int32_t read_view(void *ptr, BioLease token, BioView *out) {
    World *w = ptr;
    if (!w || !out || out->size < sizeof(*out))
        return BIO_INVALID;
    if (!token || token != w->lease) {
        out->cells = NULL;
        return BIO_STALE;
    }
    *out = (BioView){sizeof(*out), 16, 16, 16, w->state.tick, w->state.cells};
    return BIO_OK;
}

static int32_t end_read(void *ptr, BioLease token) {
    World *w = ptr;
    if (!w)
        return BIO_INVALID;
    if (!token || token != w->lease)
        return BIO_STALE;
    w->lease = 0;
    w->borrowed = 0;
    return BIO_OK;
}

int32_t bio_plugin_query(const BioHost *h, const BioPlugin **out) {
    static const BioPlugin plugin = {
        sizeof(BioPlugin), BIO_MAJOR, 2, BIO_ENGINE, ID, sizeof(ID) - 1,
        validate, create, advance, acquire, release, destroy, NULL, save, restore,
        begin_read, read_view, end_read};
    if (!h || !out || h->size < sizeof(*h) || h->major != BIO_MAJOR || h->minor < 2)
        return BIO_UNSUPPORTED;
    *out = &plugin;
    return BIO_OK;
}
