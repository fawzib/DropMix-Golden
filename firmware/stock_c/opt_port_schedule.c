#include "port_schedule.h"

void schedule_port(word a, word b, volatile ScheduleWindow frame)
{
    typedef void (*Control)(void);
    typedef word (*Anchor)(void);
    typedef void (*Update)(word, word, word);
    typedef void (*Deliver)(word, PortSchedule *, word);
    word saved;
    PortSchedule schedule;
    word origin;
    word port = frame.port;
    word previous, interval;
    PortRecord *record = PORT_RECORDS + port;
    word phase;

    schedule.type = 0;
    record->data[75] = 0;
    previous = record->data[24];
    interval = record->data[17];
    record->data[18] = record->data[79];
    record->data[19] = record->data[80];
    service_at(Update, 0xcaf0u)(port, record->data[77], record->data[78]);
    record->data[77] = 0;
    phase = record->data[24];
    while (phase < previous)
        phase += interval;
    phase -= previous;
    /* Preserve the factory's 16-bit wrap and final add-back. */
    do {
        phase -= interval;
    } while (phase + interval >= interval);
    schedule.phase = phase + interval;
    schedule.mode_id = 2;
    schedule.interval = record->data[17];
    schedule.latency = record->data[18];
    schedule.timeout = record->data[19];

    /* Resample the anchor until the port accepts the schedule. */
    do {
        wait_port(port);
        service_at(Control, 0xe4a7u)();
        service_at(SavePort, 0xd21eu)(port, &saved);
        schedule.anchor = service_at(Anchor, 0xb960u)();
        if (record->data[12] > 3) {
            service_at(SetPort, 0xd2c9u)(60, schedule.mode_id);
            service_at(SetPort, 0xd2c9u)(61, schedule.phase);
            service_at(SetPort, 0xd2c9u)(48, record->data[17]);
            service_at(SetPort, 0xd2c9u)(50, record->data[18]);
            service_at(SetPort, 0xd2c9u)(49, record->data[19]);
            service_at(SetPort, 0xd2c9u)(46, schedule.anchor);
            origin = port_offset;
            ((SetPort)(origin + 0xd2c9u))(94, service_at(PortRead, 0xd3c4u)(port));
            word options = service_at(PortRead, 0xd2deu)(95);
            service_at(SetPort, 0xd2c9u)(95, options | 2);
        }
        service_at(RestorePort, 0xd226u)(&saved);
        service_at(Control, 0xe4b0u)();
    } while (!port_ready(port));
    service_at(Deliver, 0xc942u)(port, &schedule, 0);
    rom_return_29();
}
