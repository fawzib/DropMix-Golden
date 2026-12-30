#include "temperature.h"

void measure_temperature(word a, word b, volatile ThermalWindow frame)
{
    typedef void (*Action)(word);
    typedef word (*Read)(word);
    typedef void (*Stop)(void);
    word total = 0;
    word i;
    word saved = register_gate;
    word offset;
    /* Average four samples from input 2 using the ROM reference. */
    register_gate = 0x137b;
    sensor_control |= 1;
    ((Action)(sensor_offset + 0xfb53u))(2);
    for (i = 0; i != 4; i++)
        total += ((Read)(sensor_offset + 0xfb5au))(2);
    sensor_control &= ~1u;
    ((Stop)(sensor_offset + 0xfa97u))();
    register_gate = saved;

    temperature = temperature_offset;
    if (temperature < -7)
        temperature = -7;
    else if (temperature > 7)
        temperature = 7;
    offset = temperature;
    temperature = offset + 496 - rom____libgatt_lib_db_3943(0, frame.reference,
        (total >> 2) * 446UL + (frame.reference >> 1));
    if (temperature < -40)
        temperature = -40;
    else if (temperature > 130)
        temperature = 130;

    if (radio_temperature == -100)
        radio_temperature = temperature;
    if (!(radio_hold & 2) &&
            (temperature < radio_temperature - 3 || temperature > radio_temperature + 3)) {
        radio_start = 360;
        radio_end = 688;
        radio_control = (radio_control & 0xff00) | 0xbf;
        int radio_sample = SENSOR_TEMP;
        radio_temperature = radio_sample;
        conflict_flag = 1;
        int delta = (radio_sample - 30) / 3;
        if (delta > 63)
            delta = 63;
        if (delta < -64)
            delta = -64;
        trim_delta = delta;
    } else {
        radio_control = (radio_control & 0xff00) | 0x37;
        conflict_flag = 0;
        radio_start = 0;
        radio_end = 1023;
    }

    /* Switch both ports together, with a gap between the thresholds. */
    if (SENSOR_TEMP > 50 && !(port_mask[0] & 0x8000)) {
        trim_enable &= 0xfdff;
        trim_mode = 0xff4b;
        port_mask[0] |= 0x8000;
        port_mask[1] |= 0x8000;
    }
    if (SENSOR_TEMP <= 44 && (port_mask[0] & 0x8000)) {
        port_mask[0] &= 0x7fff;
        port_mask[1] &= 0x7fff;
        trim_enable |= 0x200;
    }

    if ((word)__builtin_abs(SENSOR_TEMP - calibration_temperature) > 5) {
        int sample = SENSOR_TEMP;
        calibration_temperature = sample;
        int output = base_calibration;
        int first = *(volatile int *)&TRIM_CURVE[0].temperature;
        if (first || TRIM_CURVE[0].value) {
            int correction;
            if (sample < first) {
                correction = TRIM_CURVE[0].value;
            } else {
                /* Interpolate between adjacent settings. The last threshold
                 * shares the word at 0x9fce with the interface revision. */
                word k = 0;
                CalibrationPoint *p;
                for (;;) {
                    p = TRIM_POINT(k);
                    if (sample < TRIM_CURVE[k].temperature ||
                            sample >= TRIM_CURVE[k + 1].temperature) {
                        ++k;
                        p = TRIM_POINT(k);
                        if (k == 5) {
                            /* Outside every interval, reuse the fifth value. */
                            correction = p[-1].value;
                            break;
                        }
                        continue;
                    }
                    int start_at = p[0].temperature;
                    int base_value = p[0].value;
                    correction = base_value + (p[1].value - base_value) *
                        (sample - start_at) / (p[1].temperature - start_at);
                    break;
                }
            }
            output += correction;
            if (output < 0)
                output = 0;
            if (output > 63)
                output = 63;
        }
        ((Action)(sensor_offset + 0xf896u))(output);
    }
    if (frame.resume == 0xf4a3) {
        update_trim();
        frame.resume = 0xf4a5;
    }
    rom_return_10_temperature();
}
