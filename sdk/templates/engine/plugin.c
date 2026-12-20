#include "step.h"
#include <biosphere.h>
#include <string.h>
#define ID "example.torus"
typedef struct {
    BioRule rule;
    BioSnapshot state;
    int borrowed;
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
    if (!out || validate(rule))
        return BIO_INVALID;
    World *w = host->allocate(sizeof(World));
    if (!w)
        return BIO_NOMEM;
    w->rule = *rule;
    w->state.size = sizeof(w->state);
    w->state.tick = 0;
    memcpy(w->state.cells, rule->initial, 256);
    w->borrowed = 0;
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
    if (!w->borrowed)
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
int32_t bio_plugin_query(const BioHost *h, const BioPlugin **out) {
    static const BioPlugin plugin = {sizeof(BioPlugin), 1,        1,      BIO_ENGINE, ID,
                                     sizeof(ID) - 1,    validate, create, advance,    acquire,
                                     release,           destroy,  NULL,   save,       restore};
    if (!h || !out || h->size < sizeof(*h) || h->major != 1 || h->minor < 1)
        return BIO_UNSUPPORTED;
    *out = &plugin;
    return BIO_OK;
}
