#include "bus.h"

#define SCAN_ONE(n) \
    case n: \
        cards->count[n] = 0; \
        cards->status[n] = scan_slot(&mask, &cards->count[n], cards->slots[n], options, detailed); \
        break

void scan_slots(word mask, Cards *cards, word *options, word detailed)
{
    for (antenna_index = 0; antenna_index < 5; antenna_index++) {
        if ((1 << antenna_index) & mask) {
            select_antenna(4 - antenna_index);
            prepare_scan();
            field(1);
            delay_ticks(1500);
            switch (antenna_index) {
            SCAN_ONE(0);
            SCAN_ONE(1);
            SCAN_ONE(2);
            SCAN_ONE(3);
            SCAN_ONE(4);
            }
            field(0);
            select_antenna(0xffff);
        }
    }
}

word request_handle(word *handle)
{
    enable_bit();
    tx[0] = 0;
    write_reg(0, &tx[0]);
    tx[0] = 0xc1;
    tx[1] = *handle >> 8;
    tx[2] = *handle;
    write_reg(5, &tx[0]);
    write_reg(5, &tx[1]);
    write_reg(5, &tx[2]);
    tx[0] = 0;
    read_reg(0x2e, &tx[0]);
    tx[0] &= 0xf8;
    tx[0] |= 0;
    write_reg(0x2e, &tx[0]);
    set_receiver(1);
    tx[0] = 7;
    write_reg(0, &tx[0]);
    clear_irq();
    return wait_pin(5000);
}

word read_detail(word *handle)
{
    clear_irq();
    enable_bit();
    tx[0] = 0;
    write_reg(0, &tx[0]);
    read_reg(0x2e, &tx[0]);
    tx[0] &= 0xf8;
    tx[0] |= 4;
    write_reg(0x2e, &tx[0]);
    set_receiver(1);
    tx[0] = 0xc2;
    /* The caller sets the bank, word address and length in tx[1..3]. */
    tx[3] |= *handle >> 12;
    tx[4] = *handle >> 4;
    tx[5] = *handle << 4;
    write_reg(5, &tx[0]);
    write_reg(5, &tx[1]);
    write_reg(5, &tx[2]);
    write_reg(5, &tx[3]);
    write_reg(5, &tx[4]);
    write_reg(5, &tx[5]);
    tx[0] = 7;
    write_reg(0, &tx[0]);
    return wait_pin(5000);
}

/* Five check bits for the 17-bit inventory command. */

/* The three high bits of the scan mask choose the number of inventory
 * slots and the retry budget. Preserve the factory retry and exit order. */
