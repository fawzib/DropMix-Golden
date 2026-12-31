#include "port_reset.h"

/* Port 0 or 1. Callback roles are inferred from the PR03 call sites. */
void reset_port(word port, word *saved)
{
    typedef struct { word state[2], ready, reserved, timer; } PortTable;
    volatile PortTable *ports = (volatile PortTable *)0x9755;
    word hi, next_hi;
    dword ticks, next;
    word settings[3];
    word mask, config;
    dword started;
    PortRecord *record = PORT_RECORDS + port;
    dword now_ticks;
    dword since;
    word timing;
    word snapshot;
    word clock, origin;

    /* Cancel the outstanding timers and preserve the selected port. */
    service_at(PortInit, 0xe4a7u)();
    record->state = 0;
    record->pending = 0;
    service_at(PortAction, 0xe019u)(record->data[76]);
    record->data[76] = 0;
    service_at(PortAction, 0xb994u)(port);
    if (port_state[port] != 1 && port_state[port] != 2 && !port_ready_flag) {
        service_at(PortAction, 0xe019u)(global_timer);
        ports->timer = 0;
    }
    service_at(SavePort, 0xd21eu)(port, saved);

    /* Check the active port against the timer or a stable clock reading. */
    if (port_state[port]) {
        save_settings(settings);
        setting_a = 7;
        setting_b = 40;
        since = 0;
        timing = 0;
        for (;;) {
            word status = reset_status;
            word state = status & 7;
            if ((status & 128) && state) {
                switch (state) {
                case 1:
                    if (timing) {
                        if (rom_TimeGet32() - since > 100)
                            goto done;
                    } else {
                        since = rom_TimeGet32();
                    }
                    timing = 1;
                    break;
                /* State zero goes to the clock path at the outer test.
                 * This unreachable case keeps the compiler's timer branch
                 * aligned with PR03. It adds no runtime test. */
                case 0:
                    timing = 1;
                    break;
                default:
                    timing = 0;
                }
            } else {
                hi = 0;
                next_hi = 1;
                service_at(ReadClock, 0xd27du)(26, &hi, &ticks);
                for (;;) {
                    service_at(ReadClock, 0xd27du)(26, &next_hi, &next);
                    snapshot = hi;
                    if (snapshot == next_hi && ticks == next)
                        break;
                    hi = next_hi;
                    ticks = next;
                }
                if (5 - (rom_TimeGet32() & 0x7ffffffUL)
                        + ((((dword)snapshot << 16) | (next >> 16)) & 0x7ffffffUL) >= 116)
                    break;
            }
        }
done:
        apply_settings(settings);
    }

    service_at(SetPort, 0xd2c9u)(35, 0);
    service_at(SetPort, 0xd2c9u)(95, 0);
    /* PR03 indexes data[12] by a signed record stride here. */
    port_reset_slot[(int)port * (int)sizeof(PortRecord)] = 0;
    record->data[72] = 0;
    while (busy_latch) { }
    port_control = 0;
    origin = port_offset;
    ((SetPort)(origin + 0xd3adu))(port, service_at(PortRead, 0xd3b6u)(port));

    /* Wait for the latch to settle before switching ports. */
    save_settings(settings);
    clock = clock_control;
    setting_a = 7;
    setting_b = 70;
    setting_c = 24;
    clock_control = 0;
    if (port_state[port]) {
        word sample;
        do {
            do {
                sample = latch_a >> 12;
            } while (sample && sample != 4);
        } while (service_at(PortTicks, 0xb941u)(port) + 4 < 15);
    }
    clock_control = clock;
    apply_settings(settings);

    mask = 1u << port;
    port_toggle = mask;
    port_toggle = 0;
    selected_port = !port;
    config = service_at(PortRead, 0xd2deu)(103);
    service_at(SetPort, 0xd2c9u)(103, 0);
    global_toggle = 1;
    global_toggle = 0;

    /* Repeat the control pulse after 100 ticks if the port stays busy. */
    started = rom_TimeGet32();
    while ((port_running & 2) || busy_latch) {
        now_ticks = rom_TimeGet32();
        if (now_ticks - started > 100) {
            port_control = 3;
            port_control = 0;
            started = now_ticks;
        }
    }
    port_toggle = mask;
    port_toggle = 0;
    port_control = 3;
    service_at(SetPort, 0xd2c9u)(103, config);
}
