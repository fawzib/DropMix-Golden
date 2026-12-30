#include "display.h"

enum {
    FRAME_COMMAND = 0x80, FRAME_SIZE = 20, ALL = 255,
    WALK = 10, ROTATE = 11, PATTERN = 12, BLINK = 13, IDLE = 0xffff
};

void submit_lights(word *frame, word length)
{
    send(frame, length, 2);
}

word reset_lights(void)
{
    lights_off();
    rom_TimeDelayUSec(20000);
    return 1;
}

void send_light_reset(void)
{
    rom_memset(light_frame, 0, FRAME_SIZE);
    light_frame[0] = 0x8c;
    light_frame[1] = 0;
    submit_lights(light_frame, 2);
}

word light_number(word *index)
{
    if (*index < 10)
        return light_order[*index];
    return 0;
}

void status_update(word light, word color)
{
    light_frame[0] = FRAME_COMMAND;
    light_frame[1] = FRAME_SIZE;
    rom_memset(&light_frame[2], 0, FRAME_SIZE);
    if (light != ALL && light) {
        light_frame[2 * light] = (color >> 8) & 15;
        light_frame[2 * light + 1] = color;
    } else {
        for (light_index = 0; light_index < FRAME_SIZE; light_index++) {
            light_frame[light_index + 2] = (color >> 8) & 15;
            light_index++;
            light_frame[light_index + 2] = color;
        }
    }
    submit_lights(light_frame, 22);
}

void lights_off(void)
{
    light_frame[0] = FRAME_COMMAND;
    light_frame[1] = FRAME_SIZE;
    rom_memset(&light_frame[2], 0, FRAME_SIZE);
    submit_lights(light_frame, 22);
}

void clear_frame(void)
{
    for (light_index = 0; light_index < 22; light_index++)
        light_frame[light_index] = 0;
}

void prepare_frame(word **frame)
{
    clear_frame();
    *frame = &light_frame[2];
}

void submit_frame(word *frame, word *length, word command)
{
    if (*length > FRAME_SIZE)
        *length = FRAME_SIZE;
    light_frame[0] = command;
    light_frame[1] = *length;
    for (light_index = 0; light_index < *length; light_index++)
        light_frame[light_index + 2] = frame[light_index];
    submit_lights(light_frame, *length + 2);
}

void button_init(void)
{
    pin_mode(BUTTON_PIN, 0);
    rom_PioSetDir(BUTTON_PIN, 0);
    button_interrupt(1);
    button_state[0] = 0;
    button_state[1] = 0;
    last_press[0] = 0;
    last_press[1] = 0;
    last_press[2] = 0;
}

void button_interrupt(word enabled)
{
    if (enabled == 1)
        rom_PioSetEventMask(1UL << BUTTON_PIN, 3);
    else
        rom_PioSetEventMask(1UL << BUTTON_PIN, 0);
}

void setup_outputs(void)
{
    pin_mode(LIGHT_ENABLE, 0);
    pin_mode(13, 0);
    pin_mode(17, 0);
    rom_PioSetDir(LIGHT_ENABLE, 1);
    rom_PioSetDir(13, 1);
    rom_PioSetDir(17, 1);
    rom_PioSet(13, 0);
    drive_lights(1);
    switch_reader(1);
}

void switch_reader(word powered)
{
    drive_reader(powered);
}

void drive_lights(word level)
{
    rom_PioSet(LIGHT_ENABLE, level);
    light_bus(0);
}

void switch_lights(word powered)
{
    if (!powered)
        set_light_mode(14);
    else {
        set_light_mode(15);
        drive_lights(1);
        light_bus(1);
    }
}

void select_power(word powered)
{
    switch_reader(powered);
    switch_lights(powered);
    if (powered == 1)
        rom_SleepModeChange(0);
    else
        rom_SleepModeChange(1);
}

void light_callback(word timer)
{
    light_tick(timer);
}

void light_tick(word timer)
{
    if (light_timer == timer) {
        switch (mode) {
        case ROTATE: rotate_step(); break;
        case WALK: status_step(); break;
        case PATTERN: pattern_step(); break;
        case BLINK: blink_step(); break;
        }
        run_pending_mode();
    }
}

void indicator(void)
{
    period = 0;
    status_update(ALL, 0xfff);
    mode = IDLE;
}

void run_pending_mode(void)
{
    word i;
    if (mode == IDLE) {
        if (pending_count) {
            set_light_mode(pending_mode[0]);
            /* PR03 repeatedly replaces the head. Keep the fixed destination. */
            for (i = 0; i < 2; i++)
                pending_mode[0] = pending_mode[i + 1];
            pending_count--;
        } else
            set_light_mode(0xfffd);
    }
}

void blink_step(void)
{
    if (!(position & 1))
        status_update(ALL, 0x0f0);
    else
        lights_off();
    position++;
    if (position < 10) {
        mode = BLINK;
        period = 200000UL;
        light_timer = arm_light_timer(1, &period);
    } else
        mode = IDLE;
}

void begin_blink(void)
{
    position = 0;
    mode = BLINK;
    period = 200000UL;
    status_update(ALL, 0x0f0);
    light_timer = arm_light_timer(1, &period);
}

void pattern_step(void)
{
    if (position == 9) {
        position = 0;
        passes++;
    } else
        position++;
    status_update(light_number(&position), 0xf00);
    if (passes < 2) {
        mode = PATTERN;
        period = 100000UL;
        light_timer = arm_light_timer(1, &period);
    } else {
        mode = IDLE;
        lights_off();
    }
}

void light_pattern(void)
{
    passes = 0;
    position = 0;
    mode = PATTERN;
    period = 100000UL;
    status_update(position + 1, 0xf00);
    light_timer = arm_light_timer(1, &period);
}

void status_walk(void)
{
    position = 4;
    mode = WALK;
    period = 200000UL;
    status_step();
}

void status_step(void)
{
    word *frame;
    word length;
    prepare_frame(&frame);
    rom_memset(frame, 0, FRAME_SIZE);
    frame[2 * (4 - position)] = 15;
    frame[2 * (4 - position) + 1] = 0xfff;
    frame[2 * (9 - position)] = 15;
    frame[2 * (4 - position) + 11] = 0xfff;
    length = FRAME_SIZE;
    submit_frame(frame, &length, FRAME_COMMAND);
    if (position) {
        position--;
        period = 200000UL;
        light_timer = arm_light_timer(1, &period);
    } else {
        period = 0;
        mode = IDLE;
    }
}

void rotate_step(void)
{
    if (position == 9)
        position = 0;
    else
        position++;
    status_update(light_number(&position), 0xfff);
    period = 200000UL;
    light_timer = arm_light_timer(1, &period);
}

void begin_rotation(void)
{
    position = 5;
    mode = ROTATE;
    period = 200000UL;
    status_update(light_number(&position), 0xfff);
    light_timer = arm_light_timer(1, &period);
}

void toggle_ends(void)
{
    if (!alternate_end) {
        status_update(light_number(&alternate_end), 0x00f);
        alternate_end = 9;
    } else {
        status_update(light_number(&alternate_end), 0x00f);
        alternate_end = 0;
    }
}

void enable_pwm(word enabled)
{
    if (enabled == 1) {
        pin_mode(29, 4);
        configure_pwm(0, 0, 167, 167, 500, 167, 167, 500, 0);
        rom_PioEnablePWM(0, 1);
    } else
        rom_PioEnablePWM(0, 0);
}

void flash_all(word timer)
{
    flash_color(0xfff);
    lights_off();
}

void flash_then_sleep(word timer)
{
    flash_color(0xf00);
    select_power(0);
    set_light_mode(0xfffd);
}

void flash_color(unsigned long color)
{
    lights_off();
    status_update(ALL, (word)color);
    rom_TimeDelayUSec(65000);
    lights_off();
}

void display_report(word command)
{
    report_length = 0;
    submit_frame(&game_report, &report_length, command);
}

void set_light_mode(word next)
{
    if (mode != next) {
        if ((mode == WALK || mode == PATTERN || mode == BLINK) &&
            next != 0xfffd && next != 0xfffe && next != IDLE &&
            next != 14 && next != 15) {
            if (pending_count < 3) {
                pending_mode[pending_count] = next;
                pending_count++;
            }
        } else {
            switch (next) {
            case 9: status_update(ALL, 0xfff); break;
            case ROTATE: begin_rotation(); break;
            case WALK: status_walk(); break;
            case PATTERN: light_pattern(); break;
            case BLINK: begin_blink(); break;
            case 0xfffd:
            case IDLE:
                lights_off();
                alternate_end = 0;
                pending_count = 0;
                mode = 0xfffe;
                arm_light_timer(0, (unsigned long *)&light_timer);
                light_timer = 0;
                if (cut_light_power == 1) {
                    send_light_reset();
                    drive_lights(0);
                }
                break;
            case 16:
                indicator();
                break;
            case 14:
            case 15:
                cut_light_power = next == 14;
                break;
            }
        }
    }
}
