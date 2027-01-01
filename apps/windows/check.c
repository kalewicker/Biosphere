#include <biosphere.h>

int main(void) {
    BioHost host = {.size = sizeof(BioHost), .major = BIO_MAJOR, .minor = BIO_MINOR};
    const BioPlugin *plugin = 0;
    if (bio_plugin_query(&host, &plugin) != BIO_OK || !plugin ||
        plugin->kind != BIO_OBSERVER || !plugin->observe)
        return 1;
    uint8_t cells[256] = {1};
    BioView view = {.size = sizeof(BioView), .width = 16, .height = 16, .stride = 16, .cells = cells};
    uint64_t perimeter = 0;
    if (plugin->observe(&view, &perimeter) != BIO_OK || perimeter != 4)
        return 1;
    cells[15] = 1; /* periodic neighbor */
    return plugin->observe(&view, &perimeter) != BIO_OK || perimeter != 6;
}
