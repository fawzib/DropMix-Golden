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

void align_bits(word *data, word size)
{
    word i;
    for (i = 0; i < size; i++)
        data[i] = (data[i] << 1) | (data[i + 1] >> 7);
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
    tx[1] = 0xc0;
    tx[2] = 1;
    tx[3] = (*handle >> 12) | 0x100;
    tx[4] = ((*handle >> 8) << 4) | (*handle >> 4);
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

word detail_if_selected(word *data, word *handle, word *id, word *target)
{
    word i;
    if (request_handle(handle) == 1) {
        if (!((target[0] ^ id[0]) & 255) &&
            !((target[1] ^ id[1]) & 255) &&
            !((target[2] ^ id[2]) & 255) &&
            !((target[3] ^ id[3]) & 255) &&
            !((target[4] ^ id[4]) & 255) &&
            !((target[5] ^ id[5]) & 255)) {
            read_reg(5, &tx[0]);
            read_reg(5, &tx[1]);
            *handle = (tx[1] & 255) | (tx[0] << 8);
            if (read_detail(handle) == 1) {
                for (i = 0; i <= 32; i++)
                    read_reg(5, &data[i]);
                align_bits(data, 32);
                return 1;
            }
            return 0;
        }
        return 0;
    }
    return 0;
}

word inventory_round(word slots)
{
    word top_mask, check;
    enable_bit();
    set_receiver(0);
    fifo[0] = 0;
    fifo[1] = 0;
    fifo[2] = 0;
    top_mask = 255;
    fifo[0] = 0x8e;
    switch (slots) {
    case 0:   fifo[1] = 0; fifo[2] = 0; break;
    case 16:  fifo[1] = 2; fifo[2] = 0; top_mask = 127; break;
    case 32:  fifo[1] = 2; fifo[2] = 128; break;
    case 64:  fifo[1] = 3; fifo[2] = 0; top_mask = 127; break;
    case 128: fifo[1] = 3; fifo[2] = 128; break;
    default:  fifo[1] = 3; fifo[2] = 128;
    }
    check = check_bits(fifo, 17);
    check &= 0x3f;
    fifo[2] |= check << 2;
    fifo[2] &= top_mask;
    write_reg(5, &fifo[0]);
    write_reg(5, &fifo[1]);
    write_reg(5, &fifo[2]);
    fifo[0] = 7;
    write_reg(0, &fifo[0]);
    return wait_pin(200);
}

void next_slot(void)
{
    fifo[0] = 0x80;
    write_reg(0x0c, fifo);
    fifo[0] = 1;
    write_reg(0x33, fifo);
    set_receiver(0);
    fifo[0] = 14;
    write_reg(0x2e, fifo);
    fifo[0] = 0;
    write_reg(0, fifo);
    enable_bit();
    fifo[0] = 0;
    write_reg(5, fifo);
    fifo[0] = 7;
    write_reg(0, fifo);
    wait_pin(200);
}

/* Five check bits for the 17-bit inventory command. */
word check_bits(word *bytes, word length)
{
    word index = 0;
    word bit, used;
    word state = 9;
    word polynomial = 9;
    state <<= 3;
    polynomial <<= 3;
    while (length) {
        if (length < 8) {
            used = length;
            length = 0;
        } else {
            used = 8;
            length -= 8;
        }
        state ^= bytes[index] & (255 << (8 - used));
        index++;
        for (bit = 0; bit < used; bit++) {
            if (state & 128)
                state = (state << 1) ^ polynomial;
            else
                state <<= 1;
        }
    }
    state >>= 3;
    return state;
}

/* The three high bits of the scan mask choose the number of inventory
 * slots and the retry budget. Preserve the factory retry and exit order. */
word scan_slot(word *mask, word *count, word *data, word *options, word detailed)
{
    inventory.rounds = 0;
    inventory.max_retries = 0;
    inventory.retries = 0;
    inventory.count = 0;
    inventory.index = 0;
    inventory.result = 0;
    inventory.collision = 0;
    switch ((*mask >> 5) & 7) {
    case 7: inventory.rounds = 128; inventory.max_retries = 5; break;
    case 6: inventory.rounds = 64; inventory.max_retries = 5; break;
    case 5: inventory.rounds = 32; inventory.max_retries = 7; break;
    case 4: inventory.rounds = 16; inventory.max_retries = 10; break;
    default: inventory.rounds = 128; inventory.max_retries = 5;
    }
    clear_irq();
    if (!inventory_round(0) && !(*read_reg_0d() & 128) && !reader_error_flag())
        inventory.rounds = 0;
    clear_irq();
    if (inventory.rounds) {
        inventory_round(inventory.rounds);
        for (inventory.index = 0; inventory.index < inventory.rounds; inventory.index++) {
            if (irq == 1) {
                clear_irq();
                if (*read_reg_0d() & 128)
                    inventory.collision = 1;
                else if (*read_fifo_length() == 3) {
                    inventory.handle = reply_handle();
                    wait_pin(900);
                    if (irq == 1) {
                        if (*read_fifo_length() > 11) {
                            read_fifo(fifo, 12);
                            if (detailed == 1) {
                                if (detail_if_selected(data, &inventory.handle, fifo + 6, options) == 1) {
                                    inventory.count = 1;
                                    inventory.result = 0xa007;
                                }
                            } else if (fifo[0] != 0x28) {
                                inventory.result = 0xa002;
                                inventory.count = 0xfe;
                            } else {
                                rom_memcpy(data + inventory.count * 10, fifo + 2, 10);
                                inventory.count++;
                                if (inventory.count == 35)
                                    inventory.result = 0xa006;
                            }
                        }
                        clear_irq();
                    }
                }
            }
            if (!inventory.result) {
                if (inventory.index == inventory.rounds - 1) {
                    if (inventory.collision == 1) {
                        if (inventory.retries != inventory.max_retries) {
                            inventory.collision = 0;
                            inventory.index = 0;
                            inventory.retries++;
                            inventory_round(inventory.rounds);
                        } else
                            inventory.result = 0xa002;
                    } else
                        inventory.result = 0;
                } else
                    next_slot();
            } else
                inventory.index += inventory.rounds;
        }
    } else {
        inventory.count = 0;
        inventory.result = NO_CARDS;
    }
    *count = inventory.count;
    return inventory.result;
}
