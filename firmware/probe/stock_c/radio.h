#ifndef PR03_RADIO_H
#define PR03_RADIO_H
#include "board.h"

#include "interfaces.h"

extern word trim_offset; /* 6d85 */
extern int last_temperature; /* 9522 */
extern volatile word trim_control; /* f728 */
extern volatile word trim_bits; /* f39d */
extern word saved_trim_a; /* 9516 */
extern word saved_trim_b; /* 951c */
extern word profiles[][5]; /* 6544 */
extern word radio_offset; /* 6d66 */
extern volatile word start_control; /* f619 */
extern volatile word start_a; /* f61b */
extern volatile word start_b; /* f61a */
extern volatile word start_c; /* f621 */
extern volatile word start_d; /* f620 */
extern volatile word clock_words[3]; /* f624 */

extern volatile word interval_a; /* f686 */
extern volatile word interval_b; /* f685 */
extern volatile word start_mode; /* f622 */
extern volatile word start_trigger; /* f65c */
extern volatile word start_low; /* f646 */
extern volatile word start_high; /* f647 */
extern volatile word pull_control; /* fda1 */
extern word radio_entries[40]; /* 9bc0 */
extern word radio_group_a[32]; /* 9b80 */
extern word radio_group_b[32]; /* 9ba0 */
extern word radio_words[96]; /* 9b40 */
extern word radio_schedule[8]; /* 9b20 */
word rom____libgatt_lib_db_4439(void);
void rom_TimeGet48WithOffset(word *time, word offset);
void select_radio_profile(word profile); /* 3bd4 */
void radio_startup(void); /* 4274 */
void radio_tables(void); /* 431a */
void update_trim(void); /* 4396 */

#endif
