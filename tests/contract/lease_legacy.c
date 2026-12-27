/* An engine advertising only the ABI 1.1 prefix. No checked functions. */
#define bio_plugin_query template_query
#include "plugin.c"
#undef bio_plugin_query
#include <stddef.h>

#ifndef DECLARED_MINOR
#define DECLARED_MINOR 1
#endif
#ifndef DECLARED_SIZE
#define DECLARED_SIZE offsetof(BioPlugin, begin_read)
#endif

int32_t bio_plugin_query(const BioHost *host, const BioPlugin **out) {
    static const BioPlugin engine = {
        DECLARED_SIZE, 1, DECLARED_MINOR, BIO_ENGINE, ID, sizeof(ID) - 1,
        validate, create, advance, acquire, release, destroy, NULL, save, restore,
        NULL, NULL, NULL};
    if (!host || host->major != 1 || host->minor < 1 || !out)
        return BIO_UNSUPPORTED;
    *out = &engine;
    return BIO_OK;
}
