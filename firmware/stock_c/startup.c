#include "startup.h"
#include "bus.h"

word voltage_ok(void)
{
    word level = measure_input(0);
    if (level < 810)
        return 0;
    return 1;
}

void early_start(Startup *state)
{
    state->presses = 0;
    state->timer = 0;
    state->step = 0;
    state->reset = 0;
    state->flashes = 0;
    state->delay = 0;
    state->last_event = 0;
    pin_mode(BUTTON_PIN, 0);
    rom_PioSetDir(BUTTON_PIN, 0);
    if (!rom_PioGet(BUTTON_PIN)) {
        state->held = 1;
        state->delay = 2500000UL;
    } else
        state->held = 0;
    schedule_restart();
}

void startup_press(Startup *state)
{
    if (rom_TimeGet32() - state->last_event > 1000000UL) {
        state->last_event = rom_TimeGet32();
        renew_restart();
        switch (state->step) {
        case 0:
            state->presses++;
            state->last_event = 0;
            state->delay = 0;
            break;
        case 3:
            toggle_signal(0);
            state->step = 4;
            display_report(0x89);
            break;
        case 4:
            state->step = 5;
            display_report(0x8a);
            break;
        case 5:
            state->step = 6;
            display_report(0x8b);
            break;
        case 6:
            state->step = 7;
            show_first_light(state);
            break;
        case 7:
            flash_color(15);
            fill_green(state);
            state->step = 8;
            break;
        case 8:
            flash_color(15);
            state->step = 2;
            enable_pwm(1);
            break;
        case 2:
            enable_pwm(0);
            state->step = 9;
            show_voltage(state);
            break;
        case 9:
            state->step = 10;
            count_lights(state, 1);
            break;
        case 10:
            state->step = 11;
            break;
        case 11:
            state->delay = 0;
            state->step = 14;
            flash_all((word)state);
            break;
        case 14:
            state->delay = 0;
            state->step = 255;
            flash_then_sleep((word)state);
            break;
        default:
            state->delay = 0;
            state->reset = 0;
        }
    } else
        state->delay = 0;
}

void show_voltage(Startup *state)
{
    lights_off();
    if (!voltage_ok())
        status_update(255, 0xf00);
    else
        status_update(255, 0x0f0);
    state->delay = 1000000UL;
}

void timer_dispatch(word timer, Startup *state)
{
    state->delay = 0;
    state->reset = 0;
    switch (state->step) {
    case 0: check_presses(state); break;
    case 1: flash_step(state); break;
    case 3: display_report(0x8e); toggle_signal(1); break;
    case 10: count_lights(state, 1); break;
    case 11: count_lights(state, 15); break;
    case 9: show_voltage(state); break;
    default: state->delay = 0;
    }
}

void toggle_signal(word enabled)
{
    if (enabled == 1)
        start_signal(20);
    else
        stop_signal();
}

void check_presses(Startup *state)
{
    if (state->presses == 11) {
        state->step = 1;
        state->delay = 250000UL;
    } else
        state->reset = 1;
}

void fill_green(Startup *state)
{
    word *frame;
    word i;
    prepare_frame(&frame);
    for (i = 0; i < 20; i++) {
        frame[i] = 0;
        i++;
        frame[i] = 0xf0;
    }
    report_length = 20;
    submit_frame(frame, &report_length, 0x80);
}

void show_first_light(Startup *state)
{
    word *frame;
    prepare_frame(&frame);
    frame[0] = 0;
    frame[1] = 15;
    frame[2] = 0;
    frame[3] = 0;
    frame[4] = 0;
    frame[5] = 0;
    frame[6] = 0;
    frame[7] = 0;
    report_length = 20;
    submit_frame(frame, &report_length, 0x80);
}

void flash_step(Startup *state)
{
    word index;
    if (state->flashes < 11) {
        if (!((state->flashes + 1) & 1))
            lights_off();
        else {
            index = 1;
            status_update(light_number(&index), 0xfff);
        }
        state->flashes++;
        state->delay = 250000UL;
    } else {
        state->step = 3;
        state->delay = 250000UL;
    }
}

/* Both lights on the physical slot turn green at or above the threshold.
 * In the display frame slot zero comes last in each bank. */
#define LIGHT_PAIR(n) \
    if (state->cards->count[n] >= minimum) { \
        frame[8 - 2*(n)] = 0; \
        frame[9 - 2*(n)] = 0xf0; \
        frame[18 - 2*(n)] = 0; \
        frame[19 - 2*(n)] = 0xf0; \
    }

void count_lights(Startup *state, word minimum)
{
    word *frame;
    scan_slots(0x5f, state->cards, 0, 0);
    lights_off();
    prepare_frame(&frame);
    LIGHT_PAIR(0)
    LIGHT_PAIR(1)
    LIGHT_PAIR(2)
    LIGHT_PAIR(3)
    LIGHT_PAIR(4)
    report_length = 20;
    submit_frame(frame, &report_length, 0x80);
    state->delay = 1000000UL;
}

word classify_press(PinEvent *pins, word startup)
{
    unsigned long remaining;
    if ((word)pins->changed & (1u << BUTTON_PIN)) {
        if (press_allowed() == 1) {
            if (startup == 1) {
                remaining = 1000000UL;
                while (!rom_PioGet(BUTTON_PIN) && remaining) {
                    wait_cycle();
                    remaining--;
                }
                return !remaining ? 2 : 1;
            }
            if (rom_TimeGet32() - button_time > 750000UL) {
                button_time = rom_TimeGet32();
                return 1;
            }
            return 3;
        }
        return 3;
    }
    return 3;
}

word press_allowed(void)
{
    time_low = rom_TimeGet48(&time_high);
    now[0] = (word)time_low;
    now[1] = time_low >> 16;
    now[2] = time_high;
    next_debounce[0] = last_press[0];
    next_debounce[1] = last_press[1];
    next_debounce[2] = last_press[2];
    rom_TimeIncrement48(next_debounce, 50000);
    if (rom_TimeCmp48LT(next_debounce, now) == 1) {
        last_press[0] = now[0];
        last_press[1] = now[1];
        last_press[2] = now[2];
        return 1;
    }
    return 0;
}

word read_power(Access *event)
{
    word level;
    if (event->handle == 0x1c) {
        if (!power_level(&level)) {
            register word cid = event->connection;
            register word handle = event->handle;
            register word *reply = &level;
            rom_GattAccessRsp(cid, handle, 0, 1, reply);
            return 1;
        }
        return 0;
    }
    return 0;
}
