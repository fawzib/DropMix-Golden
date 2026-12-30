#ifndef PR03_TRIM_CALLBACKS_H
#define PR03_TRIM_CALLBACKS_H
#include "radio.h"

/* XAP's A05 ROM supplies the first two arguments in AL and AH, then
 * a caller-owned window above the local words and continuation.
 * Each hook uses the stock continuation word in the verified -Os layout.
 * These functions are ROM callbacks, never ordinary application calls. */
typedef struct {
    word reserved[4], busy;
    word skip[2], sample;
} VoltageWindow;
typedef struct {
    word low, measured, limit;
} VoltageNotice;

extern volatile word scale_control; /* f992 */
extern volatile word voltage_mux; /* f39c */
extern volatile word voltage_enable; /* f39e */
extern volatile word voltage_options; /* f3a2 */
extern word voltage_offset; /* 6d86 */
extern word voltage_limit; /* 9fb7 */
extern word last_voltage; /* 9525 */
extern word current_voltage; /* 9526 */
word rom____libgatt_lib_db_4505(void);
word rom____libgatt_lib_db_4006(void);

void check_radio_state(void); /* 4383 */
void refresh_radio_trim(void); /* 43d1 */
void calibrate_input(void); /* 43ea */
word check_voltage(word a, word b, volatile VoltageWindow frame); /* 4436 */

#endif
