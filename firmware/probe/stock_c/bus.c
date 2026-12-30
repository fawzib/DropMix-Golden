#include "bus.h"

/* Physical signals are named by the observed mailbox path. */
void light_bus(word enabled)
{
    if (enabled == 1)
        rom_PioSetModes(0x901a0UL, 16);
    else {
        rom_PioSetModes(0x901a0UL, 0);
        rom_PioSetDirs(0x901a0UL, 0x900a0UL);
        rom_PioSet(5, 0);
        rom_PioSet(7, 0);
        rom_PioSet(19, 0);
        rom_PioSet(16, 0);
    }
}

word setup_peripheral(void)
{
    peripheral_disable();
    rom_PioSetPullModes(1UL << 8, 3);
    rom_PioSetPullModes(1UL << 19, 3);
    rom_PioSetPullModes(1UL << 16, 3);
    light_bus(1);
    set_peripheral_mode(1);
    load_peripheral(0x1d9);
    *(volatile word *)0xe820 = 0;
    *(volatile word *)0xe824 = 2;
    peripheral_enable();
    return 1;
}

word send(word *data, word length, word sync)
{
    peripheral_disable();
    peripheral_enable();
    if (!bus_busy) {
        peripheral_pack(data, length);
        if (sync == 1) {
            transfer_limit = 87;
            tx_box[11] = 0;
        } else {
            transfer_limit = 900;
            tx_box[11] = 0x1111;
        }
        request_transfer();
        return peripheral_finish(transfer_limit);
    }
    return 0;
}

word receive(word *address, word *data, word length, word sync)
{
    if (!bus_busy) {
        read_request[0] = *address;
        read_request[1] = 255;
        send(read_request, length, sync);
        peripheral_unpack(data, length);
        return 1;
    }
    return 0;
}

void unpack_record(word *data, word length)
{
    byte_index = 0;
    rx_index = 0;
    for (byte_index = 0; byte_index < length + 1; byte_index++) {
        high_byte = rx_box[rx_index];
        high_byte >>= 8;
        high_byte &= 255;
        low_byte = rx_box[rx_index];
        low_byte &= 255;
        rx_index++;
        /* The first low byte is the command response. */
        if (!byte_index)
            data[byte_index] = high_byte;
        else {
            data[byte_index] = low_byte;
            byte_index++;
            data[byte_index] = high_byte;
        }
    }
}

void peripheral_unpack(word *data, word length)
{
    byte_index = 0;
    for (byte_index = 0; byte_index < length; byte_index++) {
        data[byte_index] = rx_box[byte_index];
        data[byte_index] >>= 8;
        data[byte_index] &= 255;
    }
}

word request_transfer(void)
{
    if (!bus_busy) {
        bus_busy = 1;
        peripheral_start();
        return 1;
    }
    return 0;
}

void peripheral_pack(word *data, word length)
{
    byte_index = 0;
    for (byte_index = 0; byte_index < length / 2; byte_index++) {
        tx_box[byte_index] = data[1];
        tx_box[byte_index] <<= 8;
        tx_box[byte_index] |= data[0];
        data += 2;
    }
    *(volatile word *)0xe820 = length & 255;
}

word reply_handle(void)
{
    word handle;
    tx_box[11] = 0xaaaa;
    request_transfer();
    peripheral_finish(4464);
    handle = rx_box[4];
    handle = (handle >> 8) | (handle << 8);
    return handle;
}

word peripheral_finish(word limit)
{
    /* The original never decrements limit. A stalled transfer can wait
     * indefinitely. This matching build deliberately preserves that behavior. */
    while (!*completion && limit)
        wait_cycle();
    *(volatile word *)0xe823 = 0;
    bus_busy = 0;
    return !!limit;
}
