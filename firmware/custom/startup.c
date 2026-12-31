#include "startup.h"
#include "bus.h"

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

/* Both lights on the physical slot turn green at or above the threshold.
 * In the display frame slot zero comes last in each bank. */
#define LIGHT_PAIR(n) \
    if (state->cards->count[n] >= minimum) { \
        frame[8 - 2*(n)] = 0; \
        frame[9 - 2*(n)] = 0xf0; \
        frame[18 - 2*(n)] = 0; \
        frame[19 - 2*(n)] = 0xf0; \
    }
