#include "interfaces.h"

word set_peer_flag(word *peer, word value)
{
    typedef word (*Compare)(word *, word *, word);
    word slot;
    if (!((Compare)(peer_offset + 0xb2a6u))(known_peer_a, peer, 5))
        slot = 0;
    else if (!((Compare)(peer_offset + 0xb2a6u))(known_peer_b, peer, 5))
        slot = 1;
    else
        return 2;
    peer_flags[slot] = value;
    return 0;
}

/* The 48-bit timer stores its least significant word first. */
void pack_time(word *result, word high, dword low)
{
    result[0] = (word)low;
    result[1] = low >> 16;
    result[2] = high;
}

void apply_adjustment(word channel)
{
    word value = rom____libgatt_lib_db_4148(channel);
    rom____libgatt_lib_db_4152(channel, (value + adjustment) & 127);
    adjustment = 0;
}

void set_radio_level(int level)
{
    int step, offset;
    word base;
    if (level > 19) {
        step = 0;
        offset = 0;
    } else {
        int delta = 20 - level;
        step = (delta + 7) / 15;
        offset = (delta * 10 + 13) / 26;
    }
    radio_pair = (radio_pair & 0xf000) | offset | (offset << 6);
    base = power_profile[0] - step;
    radio_base = base;
    radio_interval = (int)(base * 4) / 38 + 19;
    saved_radio_a = (saved_radio_a & 0xff8f) | (power_profile[3] << 4);
    saved_radio_b = (saved_radio_b & 0xff0f) | (power_profile[2] << 4);
    radio_a = (radio_a & 0xff8f) | (power_profile[3] << 4);
    radio_b = (radio_b & 0xff0f) | (power_profile[2] << 4);
    radio_c = power_profile[1];
    radio_d = 84;
}

void service_peripheral(void)
{
    word high;
    dword ticks = rom_TimeGet48(&high);
    if (!(peripheral_control & 8)) {
        if (high == previous_high && ticks - previous_ticks < 188)
            return;
        if (high == previous_high + 1 && ticks + ~previous_ticks < 188)
            return;
        previous_ticks = ticks;
        previous_high = high;
    }
    rom____libgatt_lib_db_4460(3, (word *)0xe820);
}

void load_peripheral(word header)
{
    coprocessor_control |= 0x200;
    word *program = (word *)(header + 0x2000);
    __builtin_memcpy((word *)0xe000, program + 1, *program >> 1);
    coprocessor_control |= 4;
    coprocessor_irq |= 16;
    rom____libgatt_lib_db_4277(6, 1, service_peripheral);
    register_gate = 0x137b;
    line_a = (line_a & 0xffe3) | 12;
    line_b = (line_b & 0xffe3) | 12;
    line_c = (line_c & 0xffe3) | 12;
    register_gate = 0;
}

word measure_input(word channel)
{
    typedef void (*Select)(word, word);
    word saved = register_gate;
    word result;
    register_gate = 0x137b;
    ((Select)(input_offset + 0xf78cu))(channel, 0);
    result = rom____libgatt_lib_db_3943(0, input_scale,
        sample_input(channel + 5) * 700UL + (input_scale >> 1));
    input_mask &= ~(1u << channel);
    register_gate = saved;
    return result;
}

word filter_event(word event, word *data)
{
    switch (event) {
    case 0x42:
        forward_link_event(data + 1);
        return 1;
    case 0xab6:
        data[1] = rom____libgatt_lib_db_40(data[1]);
        if (data[1] == 0xffff)
            return 1;
        break;
    case 0x3e:
        reset_pending();
        break;
    case 5:
        adjustment_a = 0;
        adjustment_b = 0;
        adjustment = 0;
        break;
    }
    return rom____libgatt_lib_db_73(event, data);
}

word filter_data(word cid, word *data, word count, word flags)
{
    typedef word (*Deliver)(word, word *, word, word);
    if (flags && count > 3 && count < 28 && data[0] == count - 4)
        return ((Deliver)(reply_offset + 0x956bu))(cid, data, count, flags);
    return 1;
}

word refresh_advertising(void)
{
    typedef void (*Send)(word *, word, word);
    word mode_id = adv_mode;
    word type = adv_type;
    word length = adv_length;
    word ready = application_state;

    if (!ready && adv_status != 1)
        return 12;
    if (length && ready) {
        if (adv_flags_size != 1)
            return 12;
        adv_flags &= ~3u;
        if (mode_id >= 2 && mode_id <= 4) {
            if (type == 2)
                adv_flags |= 1;
            else if (type == 3)
                adv_flags |= 2;
        }
    }
    ((Send)(timer_offset + 0xcee4u))(adv_bytes, length, 0);
    word response_size = reply_length;
    ((Send)(timer_offset + 0xcee4u))(reply_bytes, response_size, 1);
    return 0;
}
