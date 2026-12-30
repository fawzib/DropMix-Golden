#ifndef PR03_STARTUP_H
#define PR03_STARTUP_H
#include "board.h"

#include "display.h"

typedef struct {
    word held, timer;
    unsigned long delay;
    word presses, step, reset, flashes;
    unsigned long last_event;
    Cards *cards;
} Startup;

word voltage_ok(void); /* 137e */
void early_start(Startup *state); /* 2cf5 */
void startup_press(Startup *state); /* 2d5c */
void show_voltage(Startup *state); /* 2e38 */
void timer_dispatch(word timer, Startup *state); /* 2e54 */
void toggle_signal(word enabled); /* 2e8a */
void check_presses(Startup *state); /* 2ea4 */
void fill_green(Startup *state); /* 2eb8 */
void show_first_light(Startup *state); /* 2ee4 */
void flash_step(Startup *state); /* 2f1d */
void count_lights(Startup *state, word minimum); /* 2f4b */
word read_power(Access *event); /* 2ff5 */

word measure_input(word channel); /* 3d49 */
word power_level(word *result); /* 3288 */
void start_signal(word level); /* 3e14 */
void stop_signal(void); /* 3e1b */
void schedule_restart(void); /* 0d05 */
void renew_restart(void); /* 0d18 */
word rom_PioGet(word pin);
unsigned long rom_TimeGet32(void);

extern unsigned long button_time; /* 6d35 */
extern word next_debounce[3]; /* 6e4c */
extern word time_high; /* 6e51 */
extern word now[3]; /* 6e52 */
extern unsigned long time_low; /* 6e55 */
extern unsigned long rom_TimeGet48(word *high);
extern void rom_TimeIncrement48(word *time, word increment);
extern word rom_TimeCmp48LT(word *a, word *b);
word press_allowed(void); /* 2872 */
typedef struct { word event, other; unsigned long changed; } PinEvent;
word classify_press(PinEvent *pins, word startup); /* 2810 */
#endif
