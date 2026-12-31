#include "port_update.h"

void update_port(word a, word b, volatile UpdateWindow frame)
{
    typedef void (*Dispatch)(word, word, word);
    typedef void (*Notify)(word);
    PortUpdate *data;
    word origin;
    word delayed;
    word type;
    word port;
    PortRecord *record;
    word target;
    word distance;
    word mask;
    word packed[3];
    word interval;
    dword enabled;

    type = frame.type;
    data = frame.data;
    port = frame.port;
    record = PORT_RECORDS + port;
    if (!record->data[12])
        return;
    if (record->data[12] >= 2 && record->data[12] <= 5) {
        if (type == 5 || type == 6 || type == 2 || type == 13)
            return;
        /* Both reads use the ready field at offset two in the port table. */
        if ((port_ready_flag && type != 4) || (!((word *)0x9755)[2] && type != 3)) {
            origin = port_offset;
            ((Dispatch)(origin + 0xb762u))(0, service_at(PortRead, 0xb8afu)(port), 61);
            service_at(Notify, 0xbcb6u)(port);
            rom_return_50_reject();
        }
        return;
    }
    if (record->data[12] != 6)
        return;
    if (type == 0)
        target = (data->limit_hi << 8) | data->limit_lo;
    else if (type == 1)
        target = (data->next_hi << 8) | data->next_lo;
    else
        return;

    /* The target and distance wrap at 16 bits. */
    distance = target - read_port(59);
    if (distance > 0x8000) {
        service_at(SetPort, 0xbdfcu)(port, 0);
        rom_return_50_complete();
    }
    interval = read_port(2);
    if (distance < 5)
        delayed = 0;
    else
        delayed = !!interval;
    mask = 1 << (type + 3);
    if (delayed)
        exchange_values(96, (mask << 8) | (1 << type), target - 3, interval > 255 ? 255 : interval);

    if (!type) {
        exchange_values(60, data->flags, 0, 0);
        exchange_values(61, (data->interval_hi << 8) | data->interval_lo, 0, 0);
        exchange_values(48, (data->offset_hi << 8) | data->offset_lo, 0, 0);
        exchange_values(50, (data->next_hi << 8) | data->next_lo, 0, 0);
        exchange_values(49, (data->tail_hi << 8) | data->tail_lo, 0, 0);
        exchange_values(46, target, 0, 0);
    } else {
        rom____libgatt_lib_db_3924(packed, data, 5);
        packed[2] &= 31;
        exchange_values(21, packed[0], packed[1], packed[2]);
        exchange_values(47, target, 0, 0);
    }
    if (!delayed) {
        exchange_values(95, read_port(95) | mask, 0, 0);
        enabled = read_long_port(62) | (1 << type);
        exchange_values(62, (word)enabled, enabled >> 16, 0);
    }
    record->data[75] = type;
    rom_return_50_complete();
}
