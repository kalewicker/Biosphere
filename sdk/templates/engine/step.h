#include <biosphere.h>
#include <string.h>

static void step(const BioRule *rule, uint8_t cells[256]) {
    uint8_t next[256];
    for (unsigned i = 0; i < 256; ++i) {
        unsigned n = 0;
        for (int y = -1; y <= 1; ++y)
            for (int x = -1; x <= 1; ++x)
                if (x || y)
                    n += cells[((i / 16 + y + 16) % 16) * 16 + ((i % 16 + x + 16) % 16)];
        next[i] = ((cells[i] ? rule->survival : rule->birth) >> n) & 1;
    }
    memcpy(cells, next, 256);
}
