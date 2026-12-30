#include "inventory.h"

int inventory_report(unsigned sequence, const InventorySlot slots[INV_SLOTS],
                     unsigned char out[INV_LENGTH])
{
    unsigned i, version = 1;
    if (!slots || !out) return 0;
    for (i = 0; i < INV_SLOTS; ++i) {
        unsigned n = slots[i].count, mask = slots[i].technologies;
        unsigned families = mask & (31u | INV_MODE3 | INV_EPC_UID), bits = 0;
        if (n > INV_UNOBSERVED || mask > 255u) return 0;
        if (mask & (INV_MODE3 | INV_EPC_UID)) version = 2;
        if (n == 0 || n >= INV_COLLISION) {
            if (mask) return 0;
            continue;
        }
        if (!families) return 0;
        while (families) {
            bits += families & 1u;
            families >>= 1;
        }
        if (bits > n) return 0;
        if ((mask & INV_CLASSIC_PROFILE) && (n != 1 || mask != (INV_A | INV_CLASSIC_PROFILE)))
            return 0;
    }
    out[0] = 0x47;
    out[1] = (unsigned char)version;
    out[2] = (unsigned char)((sequence >> 8) & 255u);
    out[3] = (unsigned char)(sequence & 255u);
    for (i = 0; i < INV_SLOTS; ++i) {
        out[4 + 2*i] = (unsigned char)slots[i].count;
        out[5 + 2*i] = (unsigned char)slots[i].technologies;
    }
    return 1;
}
