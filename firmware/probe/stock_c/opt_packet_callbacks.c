#include "packet_callbacks.h"

void send_port_packet(word a, word b, volatile PacketWindow frame)
{
    word saved, high, state[2];
    dword stamp;
    word *input;
    word end;
    dword scheduled, current;
    word port;
    word *source;
    word length;
    int required;
    word *head;
    word kind;
    PortRecord *record;
    word token, slot, used;
    PortSlot *target;
    word *buffer;
    word offset;
    /* A05 saves its return PC immediately before the caller's frame. */
    volatile word *continuation = (volatile word *)((word)&frame - 1);
    port = frame.port;
    input = frame.packet;
    record = port_records + port;
    if (adjustment)
        goto busy;
    source = input + 1;
    length = (input[1] >> 8) & 31;
    used = length + 2;
    required = port_records[port].data[12] < 4 ? used : length + 6;
    end = rom____libgatt_lib_db_4149(port);
    int space = end - rom____libgatt_lib_db_4148(port);
    space--;
    if (space < 0)
        space += 128;
    if (space < required)
        goto busy;
    /* The 128-word ring always leaves one word unused. */
    if (space == 127 && !port_ready_flag && record->data[18]) {
        rom____libgatt_lib_db_4118(port, &saved);
        token = read_port(0x25);
        write_port(0x34, (word)&high, (word)&stamp);
        scheduled = stamp;
        current = rom_TimeGet32();
        rom____libgatt_lib_db_4123(&saved);
        if (token == 0xca && (long)(scheduled - current) < port_margin) {
            port_mask[0] |= 0x1000;
            frame.reply = 4;
            *continuation = 0xc908;
            return;
        }
    }
    if (source[0] & 0x8000) {
        for (slot = 0; slot < 4; slot++) {
            if (port_slots[slot].channel == 2) {
                port_slots[slot].channel = port;
                port_slots[slot].id = source[1] & 255;
                target = &port_slots[slot];
                target->offset = rom____libgatt_lib_db_4148(port);
                break;
            }
        }
        if (slot >= 4) {
busy:
            PORT_RECORDS[port].data[71] = 1;
            frame.reply = 4;
            *continuation = 0xc908;
            return;
        }
        source[0] &= 0x7fff;
    }
    kind = source[0] & 3;
    frame.reply = kind;
    rom____libgatt_lib_db_3944(state);
    head = rom____libgatt_lib_db_3947(rom____libgatt_lib_db_4150(port));
    offset = rom____libgatt_lib_db_4148(port);
    buffer = head + offset;
    rom____libgatt_lib_db_3925(buffer, source, used);
    if (PORT_RECORDS[port].data[12] > 3) {
        rom____libgatt_lib_db_4316(port, length, kind, 0);
        buffer[1] += 4;
    }
    rom____libgatt_lib_db_3945(state);
    if (adjustment_b && kind != 3)
        adjustment = required;
    else {
        rom____libgatt_lib_db_4152(port, (rom____libgatt_lib_db_4148(port) + required) & 127);
        if (port_ready_flag) {
            rom____libgatt_lib_db_4118(port, &saved);
            rom____libgatt_lib_db_4122(0x38, (word)&high, (word)&stamp);
            rom____libgatt_lib_db_4123(&saved);
            pack_time(port_baseline, high, stamp);
        }
    }
    *continuation = 0xc8f6;
}
