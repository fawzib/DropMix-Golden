#ifndef PR03_DISPLAY_H
#define PR03_DISPLAY_H
#include "board.h"

extern word light_frame[22]; /* 6d1f */
extern word light_index; /* 6e4b */
extern word light_order[10]; /* 651f */
extern word button_state[2]; /* 6e4f */
extern word last_press[3]; /* 6e57 */
extern word pending_mode[3]; /* 6d49 */
extern word pending_count; /* 6d4c */
extern word light_timer; /* 6d4d */
extern word mode; /* 6d4e */
extern unsigned long period; /* 6d4f */
extern word position; /* 6d51 */
extern word passes; /* 6d52 */
extern word cut_light_power; /* 6d53 */
extern word alternate_end; /* 6d54 */
extern word game_report; /* 6d55 */
extern word report_length; /* 6d56 */

void submit_lights(word *frame, word length); /* 26dd */
word reset_lights(void); /* 26e7 */
void send_light_reset(void); /* 26f0 */
word light_number(word *index); /* 2704 */
void status_update(word light, word color); /* 2714 */
void lights_off(void); /* 2767 */
void clear_frame(void); /* 277c */
void prepare_frame(word **frame); /* 2790 */
void submit_frame(word *frame, word *length, word command); /* 2798 */
void button_init(void); /* 27d0 */
void button_interrupt(word enabled); /* 27f9 */
void setup_outputs(void); /* 2a43 */
void switch_reader(word powered); /* 2a69 */
void switch_lights(word powered); /* 2a6f */
void drive_lights(word level); /* 2a7e */
void set_light_mode(word next); /* 2a89 */
void light_tick(word timer); /* 2b1d */
void indicator(void); /* 2b43 */
void run_pending_mode(void); /* 2b54 */
void blink_step(void); /* 2b7c */
void begin_blink(void); /* 2baa */
void pattern_step(void); /* 2bc6 */
void light_pattern(void); /* 2bfd */
void status_walk(void); /* 2c1d */
void status_step(void); /* 2c2d */
void rotate_step(void); /* 2c97 */
void begin_rotation(void); /* 2cbc */
void toggle_ends(void); /* 2cda */
void enable_pwm(word enabled); /* 2d2f */
void flash_all(word timer); /* 2e10 */
void flash_then_sleep(word timer); /* 2e19 */
void flash_color(unsigned long color); /* 2e26 */
void display_report(word command); /* 2e96 */

void select_power(word powered); /* 0c99 */
void light_callback(word timer); /* 0d5f */
word arm_light_timer(word enabled, unsigned long *interval); /* 0d65 */

void rom_PioEnablePWM(word channel, word enabled);
word configure_pwm(word channel, word mode_id, word a, word b, word c, word d, word e, word f, word g); /* 3d83 */

#endif
