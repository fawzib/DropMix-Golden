#include "radio.h"

void select_radio_profile(word profile)
{
    typedef int (*Measure)(void);
    power_profile = profiles[profile];
    set_radio_level(((Measure)(radio_offset + 0xf93bu))());
}

void radio_startup(void)
{
    word saved = rom____libgatt_lib_db_4439();
    word time[3];

    start_control = (start_control & 0x7f00) | 42;
    start_a = 0x4129;
    start_b = 0x7176;
    start_c = 0x5555;
    start_d = 0x55;
    rom_TimeGet48WithOffset(time, 100);
    volatile word *clock = &clock_words[2];
    clock[0] = time[0];
    clock[-1] = time[1];
    clock_words[0] = time[2];
    interval_a = 100;
    interval_b = 0;
    start_mode = 1;
    rom_TimeDelayUSec(150);
    start_trigger = 3;
    start_trigger = 2;
    start_trigger = 0;
    rom_TimeDelayUSec(50);
    start_mode = 2;
    rom____libgatt_lib_db_4443(saved);
    start_low = 0xfd00;
    start_high = 0xff91;
}

void radio_tables(void)
{
    word channel;
    word *entry;
    pull_control = i2c_pull;
    for (channel = 0; channel < 39; channel++) {
        word *value = (word *)0x9bc0 + channel;
        if (((*value + 4) & 63) < 9)
            *value -= 0x1a00;
        else
            *value -= 0x1000;
    }
    radio_entries[39] += 0x1000;
    radio_group_b[10] = radio_group_a[10] = 6;
    radio_start = 360;
    radio_end = 688;
    radio_group_b[17] = radio_group_a[17] = 192;
    radio_group_b[14] = radio_group_a[14] = 0x70e;
    radio_group_b[15] = radio_group_a[15] = 0xc12;
    radio_group_b[23] = radio_group_a[23] = 64;
    for (entry = radio_words + 55; entry != radio_words + 3; entry--)
        entry[4] = *entry;
    entry[-2] = 0xec3f;
    entry[1] = 0x23d;
    entry[34] = 0xec3b;
    entry[37] = 0x23d;
    radio_schedule[0] = 0x407;
    radio_schedule[2] = 0xd08;
    radio_schedule[4] = 0x52f;
    radio_schedule[6] = 0xe10;
    radio_schedule[7] = 0xe31;
}

void update_trim(void)
{
    typedef int (*Measure)(void);
    word saved = register_gate;
    word bits;
    register_gate = 0x137b;
    trim_control &= 0xf1ff;
    line_c &= 0xfcff;
    last_temperature = ((Measure)(trim_offset + 0xf93bu))();
    bits = last_temperature < 40 ? 2 : 0;
    trim_bits = (trim_bits & 0xf1ff) | (bits << 9);
    saved_trim_a = (saved_trim_a & 0xf1ff) | (bits << 9);
    saved_trim_b = (saved_trim_b & 0xf1ff) | (bits << 9);
    register_gate = saved;
}
