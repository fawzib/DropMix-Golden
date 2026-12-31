#include "ports.h"

void port_one_irq(void)
{
    word events = pending_1;
    ack_1 = events;
    service_port(1, events);
}

void port_zero_irq(void)
{
    word events = pending_0;
    ack_0 = events;
    service_port(0, events);
}

void service_port(word port, word events)
{
    typedef void (*Dispatch)(word, word, word);
    typedef void (*Notify)(word);
    word saved;
    service_at(SavePort, 0xd21eu)(port, &saved);
    handle_port(port, events & 0xffb7);
    if ((events & 8) && port_state[port]) {
        wait_port(port);
        handle_port(port, 8);
    }
    if (events & 64) {
        if (port_state[port] == 6 && (port_bits & (2u << (port * 4)))) {
            service_at(Dispatch, 0xb762u)(0, service_at(PortRead, 0xb8afu)(port), 40);
            service_at(Notify, 0xbcb6u)(port);
        } else {
            service_at(SetPort, 0xbdfcu)(port, 0);
        }
    }
    if (events & 0x1000) {
        port_mask[port] &= 0xefff;
        service_at(Notify, 0xe3f6u)(1);
    }
    service_at(RestorePort, 0xd226u)(&saved);
}

void report_timing(word port)
{
    word saved;
    word high_a, high_b, high_c;
    dword a, b, c;
    word first[3], delta[3];
    word *message;
    word slots;
    message = service_at(NewEvent, 0xb6e8u)(0xab6, 9);
    wait_port(port);
    service_at(SavePort, 0xd21eu)(port, &saved);
    service_at(ReadClock, 0xd27du)(0x55, &high_a, &a);
    service_at(ReadClock, 0xd27du)(0x53, &high_b, &b);
    service_at(ReadClock, 0xd27du)(0x38, &high_c, &c);
    slots = service_at(PortRead, 0xd2deu)(0);
    service_at(RestorePort, 0xd226u)(&saved);

    pack_time(first, high_a, a);
    pack_time(delta, high_b, b);
    rom_TimeSub48(delta, delta, first);
    if (delta[1] || delta[2])
        delta[0] = 0xffff;
    message[2] = delta[0];
    rom_TimeIncrement48(first, port_delay);
    rom_TimeSub48(message + 6, first, port_baseline);
    pack_time(delta, high_c, c);
    rom_TimeSub48(delta, delta, first);
    pack_time(first, 0, slots * 1250UL);
    rom_TimeSub48(message + 3, delta, first);
    message[1] = service_at(PortRead, 0xb8afu)(port);
    service_at(PostEvent, 0xb620u)(message);
}

void handle_port(word port, word events)
{
    word saved;
    word state[2];
    word tail_status;
    word *message;
    word status;
    if (events & 0x4000) {
        if (port_state[port] == 6) {
            PortRecord *record = PORT_RECORDS + port;
            if (record->state == 3)
                record->pending = 0;
            if (record->state == 2) {
                if (!port_ready_flag) {
                    service_at(SavePort, 0xd21eu)(port, &saved);
                    status = service_at(PortRead, 0xd2deu)(0x1d);
                    service_at(RestorePort, 0xd226u)(&saved);
                    if ((status & 7) == 6) {
                        port_config = 0x4b4b;
                        goto ack;
                    }
                    port_config = 0x7f4a;
                }
                {
                    message = service_at(NewEvent, 0xb6e8u)(0xaf8, 3);
                    if (message) {
                        message[1] = service_at(PortRead, 0xb8afu)(port);
                        message[2] = 2;
                        service_at(PostEvent, 0xb620u)(message);
                    }
                }
            }
        }
ack:
        events &= 0xbfff;
    }
    /* PR03 tests the two event bits separately. Keep the second read. */
    if (!(events & 4))
        goto forward;
    if (events & 64)
        goto forward;
    if ((adjustment || adjustment_a)
            && (port_state[port] == 6 || port_state[port] == 4)) {
        typedef word *(*Base)(word);
        word *base;
        word mode_id;
        service_at(RestorePort, 0xb597u)(state);
        word origin = port_offset;
        base = ((Base)(origin + 0xb5b9u))(service_at(PortRead, 0xd3f2u)(port));
        mode_id = base[service_at(PortRead, 0xd3a6u)(port)] & 3;
        service_at(RestorePort, 0xb5a0u)(state);
        if (mode_id == 2) {
            if (adjustment)
                apply_adjustment(port);
            if (adjustment_a)
                report_timing(port);
        }
    }
forward:
    service_at(SetPort, 0xc351u)(port, events);
    if ((events & 0x8000) && port_state[port]) {
        wait_port(0);
        service_at(SavePort, 0xd21eu)(port, &saved);
        tail_status = service_at(PortRead, 0xd2deu)(0x25);
        service_at(RestorePort, 0xd226u)(&saved);
        if (tail_status == 0xca) {
            word i;
            signal_control |= 4;
            for (i = 0; i < 100; i++)
                wait_cycle();
            signal_control &= ~4u;
        }
    }
}
