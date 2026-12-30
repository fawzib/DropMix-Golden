/* Snapshot from the reader's own completed inventory. One element per
 * Bluetooth octet even if the XAP compiler uses a 16-bit char. */
#ifndef GOLDEN_INVENTORY_H
#define GOLDEN_INVENTORY_H

enum {
    INV_SLOTS = 5, INV_LENGTH = 14,
    INV_A = 1, INV_B = 2, INV_F = 4, INV_V = 8, INV_OTHER = 16,
    INV_CLASSIC_PROFILE = 32, INV_MODE3 = 64, INV_EPC_UID = 128,
    INV_COLLISION = 253, INV_ERROR = 254, INV_UNOBSERVED = 255
};

typedef struct {
    unsigned count;
    unsigned technologies;
} InventorySlot;

/* Left to right. Sequence advances once per actual scan, never on a BLE
 * read. Publish the result atomically to the owner's read-only service.
 * Failure means no new report. Do not return a partially written buffer. */
int inventory_report(unsigned sequence, const InventorySlot slots[INV_SLOTS],
                     unsigned char out[INV_LENGTH]);
#endif
