#include "rom_exits.h"

void resume_advertising(word a, word b, word caller)
{
    volatile word *resume = (volatile word *)((word)&caller - 1);
    if (!refresh_advertising())
        *resume = 0x8f8f;
    else
        rom_return_10(12);
}

void check_link_mode(void)
{
    typedef word (*Check)(void);
    if (adv_mode == 3 && ((Check)(interface_offset + 0xcd67u))())
        rom_return_7(12);
}

void choose_port_mode(word a, word b, volatile LinkModeWindow frame)
{
    if ((frame.kind & 15) == 5) {
        if (get_interface_revision() > 6)
            port_active = 1;
        else
            rom_return_11(17);
    } else {
        port_active = 0;
    }
}

void handle_event_six(word a, word b, volatile EventWindow frame)
{
    word type = frame.kind;
    word event = frame.event;
    if (type == 6) {
        finish_link_event(event, event_data);
        rom_return_3();
    }
}

void finish_advertisement(word a, word b, volatile AdvertResult frame)
{
    volatile word result = 0;
    if (frame.resume == 0x8f91) {
        result = rom____libgatt_lib_db_4084();
        if (!result && adv_type == 2 && adv_status == 2)
            frame.resume = 0x8fa5;
        rom_return_8(result);
    }
}

void configure_timeout(word a, word b, volatile TimeoutWindow frame)
{
    typedef void (*Cancel)(word);
    if (link_pc == 0xe060 && frame.resume == 0xe0ea) {
        word callback = frame.callback;
        if (timeout_offset + 0x92a6u != callback)
            return;
        if (timeout_units)
            frame.delay = timeout_units * 10000UL;
        else {
            ((Cancel)(timeout_offset + 0xe019u))(timeout_id);
            rom_return_14(0);
        }
    }
}
