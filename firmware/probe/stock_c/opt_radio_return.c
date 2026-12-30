#include "radio_return.h"

void radio_state_done(word a, word b, volatile RadioStateWindow frame)
{
    if (frame.state == 10)
        rom_return_19();
}

void select_radio_trim(word a, word b, volatile ModeWindow frame)
{
    word mode_id = frame.mode_id;
    word *values = !mode_id && trim_group == 2 ? trim_sets[1] : trim_sets[0];
    register_gate = 0x137b;
    __builtin_memcpy((word *)0xf39d, values, 6);
    if (mode_id) {
        mode_control &= ~2u;
    } else {
        __builtin_memcpy((word *)0xf00a, radio_group_b, 32);
        mode_control |= 2;
    }
    register_gate = 0;
    active_mode = mode_id;
    rom_return_2();
}
