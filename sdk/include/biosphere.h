#ifndef BIOSPHERE_H
#define BIOSPHERE_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

/* ABI 1.0 prefix with an optional 1.1 checkpoint extension. All calls synchronous.
 * No pointer crosses an allocator boundary. Views expire at release_view. */
#define BIO_MAJOR 1u
#define BIO_MINOR 1u
#define BIO_ENGINE 1u
#define BIO_OBSERVER 2u
#define BIO_OK 0
#define BIO_UNSUPPORTED 1
#define BIO_INVALID 2
#define BIO_BUSY 3
#define BIO_BUDGET 4
#define BIO_NOMEM 5

typedef struct {
    uint32_t size, major, minor;
    void *(*allocate)(uint64_t bytes);
    void (*deallocate)(void *);
    void (*diagnostic)(const char *, uint32_t length);
} BioHost;

/* outer-totalistic.v1: 16x16 periodic row-major binary grid. Bit k selects k neighbors. */
typedef struct {
    uint32_t size, birth, survival, stop;
    uint8_t initial[256];
} BioRule;
typedef struct {
    uint32_t size, width, height, stride, tick;
    const uint8_t *cells;
} BioView;
typedef struct {
    uint32_t size, tick;
    uint8_t cells[256];
} BioSnapshot;
typedef struct {
    uint32_t size, major, minor, kind;
    const char *id;
    uint32_t id_length;
    int32_t (*validate)(const BioRule *);
    int32_t (*create)(const BioHost *, const BioRule *, void **);
    int32_t (*advance_until)(void *, uint32_t tick, uint32_t max_steps);
    int32_t (*acquire_view)(void *, BioView *);
    int32_t (*release_view)(void *);
    void (*destroy)(const BioHost *, void *);
    int32_t (*observe)(const BioView *, uint64_t *value);
    /* Optional in 1.1. Only restore into the creating rule profile. */
    int32_t (*save)(void *, BioSnapshot *);
    int32_t (*restore)(void *, const BioSnapshot *);
} BioPlugin;

typedef int32_t (*BioQuery)(const BioHost *, const BioPlugin **);
#if defined(__GNUC__)
__attribute__((visibility("default")))
#endif
int32_t
bio_plugin_query(const BioHost *, const BioPlugin **);
#ifdef __cplusplus
}
#endif
#endif
