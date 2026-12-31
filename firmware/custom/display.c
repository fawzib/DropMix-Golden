#include "display.h"

enum {
    FRAME_COMMAND = 0x80, FRAME_SIZE = 20, ALL = 255,
    WALK = 10, ROTATE = 11, PATTERN = 12, BLINK = 13, IDLE = 0xffff
};

word reset_lights(void)
{
    lights_off();
    rom_TimeDelayUSec(20000);
    return 1;
}

void lights_off(void)
{
    light_frame[0] = FRAME_COMMAND;
    light_frame[1] = FRAME_SIZE;
    rom_memset(&light_frame[2], 0, FRAME_SIZE);
    submit_lights(light_frame, 22);
}

void prepare_frame(word **frame)
{
    clear_frame();
    *frame = &light_frame[2];
}

void submit_frame(register word *frame, register word *length, register word command)
{
    if (*length > FRAME_SIZE)
        *length = FRAME_SIZE;
    light_frame[0] = command;
    light_frame[1] = *length;
    for (light_index = 0; light_index < *length; light_index++)
        light_frame[light_index + 2] = frame[light_index];
    submit_lights(light_frame, *length + 2);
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

void switch_reader(register word powered)
{
    drive_reader(powered);
}

void light_callback(register word timer)
{
    light_tick(timer);
}

void begin_blink(void)
{
    position = 0;
    mode = BLINK;
    period = 200000UL;
    status_update(ALL, 0x0f0);
    light_timer = arm_light_timer(1, &period);
}

void status_walk(void)
{
    position = 4;
    mode = WALK;
    period = 200000UL;
    status_step();
}

void begin_rotation(void)
{
    position = 5;
    mode = ROTATE;
    period = 200000UL;
    status_update(light_number(&position), 0xfff);
    light_timer = arm_light_timer(1, &period);
}
