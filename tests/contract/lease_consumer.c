/* Standalone C11 consumer. Only the installed SDK header is needed. */
#include <biosphere.h>
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(expr)                                                                                \
    do {                                                                                           \
        if (!(expr)) {                                                                             \
            fprintf(stderr, "lease consumer line %d: %s\n", __LINE__, #expr);                      \
            return 1;                                                                              \
        }                                                                                          \
    } while (0)

static unsigned allocations, releases;

static void *allocate(uint64_t bytes) {
    ++allocations;
    return malloc(bytes);
}
static void deallocate(void *ptr) {
    ++releases;
    free(ptr);
}

int main(int argc, char **argv) {
    CHECK(argc == 2);
    void *module = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
    CHECK(module);
    BioQuery query = (BioQuery)dlsym(module, "bio_plugin_query");
    CHECK(query);
    BioHost host = {sizeof(host), BIO_MAJOR + 1, BIO_MINOR, allocate, deallocate, NULL};
    const BioPlugin *p = NULL;
    CHECK(query(&host, &p) == BIO_UNSUPPORTED && !p && !allocations);
    host.major = BIO_MAJOR;
    host.minor = 1;
    CHECK(query(&host, &p) == BIO_UNSUPPORTED && !p);
    host.minor = BIO_MINOR;
    CHECK(query(&host, &p) == BIO_OK && p && p->size >= sizeof(*p));
    CHECK(p->major == BIO_MAJOR && p->minor == 2 && p->kind == BIO_ENGINE);
    CHECK(p->begin_read && p->read_view && p->end_read);
    BioRule rule = {sizeof(rule), 8, 12, 2, {1, 1, 1}};
    void *first = NULL, *second = NULL;
    CHECK(p->create(&host, &rule, &first) == BIO_OK && first);
    CHECK(p->create(&host, &rule, &second) == BIO_OK && second);
    BioSnapshot initial = {.size = sizeof(initial)};
    CHECK(p->save(first, &initial) == BIO_OK);
    BioView view = {.size = sizeof(view)};
    BioLease a = 0, b = 0, next = 0;
    CHECK(p->begin_read(first, &a) == BIO_OK && a);
    CHECK(p->begin_read(second, &b) == BIO_OK && b && b != a);
    CHECK(p->begin_read(first, &next) == BIO_BUSY && !next);
    CHECK(p->read_view(first, b, &view) == BIO_STALE && !view.cells);
    CHECK(p->end_read(first, b) == BIO_STALE);
    CHECK(p->release_view(first) != BIO_OK);
    CHECK(p->acquire_view(first, &view) == BIO_BUSY);
    CHECK(p->advance_until(first, 1, 1) == BIO_BUSY);
    CHECK(p->save(first, &initial) == BIO_BUSY && p->restore(first, &initial) == BIO_BUSY);
    CHECK(p->read_view(first, a, &view) == BIO_OK && view.cells && view.tick == 0);
    CHECK(memcmp(view.cells, rule.initial, 256) == 0);
    CHECK(p->end_read(first, a) == BIO_OK);
    CHECK(p->end_read(first, a) == BIO_STALE);
    CHECK(p->read_view(first, a, &view) == BIO_STALE && !view.cells);
    CHECK(p->advance_until(first, 1, 1) == BIO_OK);
    CHECK(p->restore(first, &initial) == BIO_OK);
    CHECK(p->begin_read(first, &next) == BIO_OK && next != a);
    CHECK(p->read_view(first, a, &view) == BIO_STALE && !view.cells);
    CHECK(p->end_read(first, a) == BIO_STALE);
    CHECK(p->read_view(first, next, &view) == BIO_OK && view.tick == 0);
    CHECK(p->end_read(first, next) == BIO_OK);
    CHECK(p->end_read(second, b) == BIO_OK);
    p->destroy(&host, first);
    p->destroy(&host, second);
    CHECK(allocations == 2 && releases == allocations);
    CHECK(dlclose(module) == 0);
    return 0;
}
