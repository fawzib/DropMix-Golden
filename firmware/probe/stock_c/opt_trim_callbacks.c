#include "trim_callbacks.h"

void check_radio_state(void)
{
    volatile word *resume = (word *)__builtin_frame_address(0);
    if (rom____libgatt_lib_db_4505() || rom____libgatt_lib_db_4006())
        *resume = 0xe782;
}

void refresh_radio_trim(void)
{
    typedef word (*Changed)(int, word);
    volatile word *resume = (word *)__builtin_frame_address(0);
    switch (*resume) {
    case 0xf3ea:
        *resume = 0xf3fe;
        if (((Changed)(trim_offset + 0xf93eu))(last_temperature, 4))
            update_trim();
        break;
    case 0xf407:
        update_trim();
        break;
    }
}

void calibrate_input(void)
{
    volatile word *resume = (word *)__builtin_frame_address(0) + 1;
    word saved = register_gate;
    register_gate = 0x137b;
    scale_control |= 2;
    input_scale = sample_input(1);
    scale_control &= ~2u;
    register_gate = saved;
    *resume = 0xf32e;
}

word check_voltage(word a, word b, volatile VoltageWindow frame)
{
    typedef word (*Reference)(void);
    typedef void (*Select)(word);
    typedef void (*Notify)(word, VoltageNotice *);
    volatile word *resume = (word *)__builtin_frame_address(0) + 6;

    if (frame.busy)
        return 0;
    word active = frame.sample;
    if (active) {
        word scale = ((Reference)(voltage_offset + 0xf2f2u))();
        ((Select)(voltage_offset + 0xf94du))(scale);
        register_gate = 0x137b;
        voltage_enable |= 1;
        voltage_options &= ~12u;
        voltage_mux = (voltage_mux & 0xffe0) | 8;
        voltage_mux &= 0xfc1f;
        word reading = sample_input(7);
        voltage_mux &= 0xffe0;
        voltage_options &= ~12u;
        voltage_enable &= ~1u;
        register_gate = 0;

        word value = rom____libgatt_lib_db_3943(0, scale,
            reading * 3000UL + (scale >> 1));
        /* Publish the measurement, then report only strict crossings. */
        *(volatile word *)&current_voltage = value;
        if ((value < voltage_limit && voltage_limit < last_voltage) ||
            (last_voltage < voltage_limit && voltage_limit < current_voltage)) {
            VoltageNotice notice;
            notice.low = *(volatile word *)&current_voltage < voltage_limit;
            notice.limit = voltage_limit;
            notice.measured = current_voltage;
            ((Notify)(voltage_offset + 0xf594u))(1, &notice);
            last_voltage = current_voltage;
        }
        active = 1;
    }
    *resume = 0xfa0a;
    return active;
}
