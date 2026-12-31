#include "sdk_callbacks.h"

void install_reply_handler(word a, word b, volatile HandlerWindow frame)
{
    switch (frame.opcode) {
    case 0x0e:
        frame.handler = route_0e;
        break;
    case 0x18:
        frame.handler = route_18;
        break;
    }
}

void sleep_callback(word a, word b, volatile SleepWindow frame)
{
    if (link_pc == 0xe2dd) {
        if (sleep_status & 7)
            frame.sleep = 0;
    } else if (link_pc == 0xe33a) {
        rom____libgatt_lib_db_4276();
        sleep_options |= 0x600UL;
        rom____libgatt_lib_db_4283();
    } else if (link_pc == 0xe381) {
        rom____libgatt_lib_db_4459();
    }
}

void check_reply_status(word a, word b, volatile ReplyWindow frame)
{
    word received;
    volatile word *status;
    word channel;
    word *data = frame.data;
    /* One saved link word precedes the caller's status at offset five. */
    status = (volatile word *)((word)&frame + __builtin_offsetof(ReplyWindow, status));
    received = *status;
    word entry = *data;
    if (received == 0xa05) {
        channel = entry / 3;
        if (!((word *)0x953b)[channel * 22] && peer_flags[channel])
            *status = 0xa0f;
    }
    if (!(received >= 0xa01 && received <= 0xa11) &&
        !(received >= 0xa80 && received <= 0xa9f) &&
        !(received >= 0xafd && received <= 0xaff))
        *status = 0xa0e;
}

void install_port_interrupts(word a, word b, PortWindow frame)
{
    typedef void (*RegisterIrq)(word, word, Callback);
    /* XAP saves the ROM continuation immediately before the caller's frame. */
    volatile word *continuation = (volatile word *)((word)&frame - 1);
    word port = frame.port;
    if (*continuation == 0xbcc0) {
        service_at(RegisterIrq, 0xe4beu)(11, 2, port_zero_irq);
        service_at(RegisterIrq, 0xe4beu)(12, 2, port_one_irq);
        reset_port(port, frame.saved);
        *continuation = 0xbd49;
    }
}
