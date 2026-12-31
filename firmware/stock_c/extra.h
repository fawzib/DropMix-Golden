#ifndef PR03_EXTRA_H
#define PR03_EXTRA_H
#include "platform.h"

/* Two 23-word entries. The word immediately before the table is untouched. */
typedef struct { word marker, data[22]; } LinkEntry;
typedef struct { word preceding; LinkEntry entries[2]; } StackArea;
extern StackArea stack_area; /* 96d6 */
extern word connection_config; /* 9360 */
void rom____libgatt_lib_db_74(void);
void rom_l2cap_init(void);
void rom____libgatt_lib_db_465(void);
void rom____libgatt_lib_db_139(void);
void init_link_state(void); /* 0323 */

typedef struct { word enabled, standby, pin; } Supply;
extern Supply storage_supply; /* 6d5d */

/* Absolute program-space symbols for the A05 services. The casts below
 * take code addresses in XAP small mode, never values read from RAM.
 * Calling these via typed pointers preserves the SDK's tail call. */
extern word i2c_enable_entry; /* e9fa */
extern word i2c_init_entry; /* ea22 */
extern word i2c_clock_entry; /* ea1b */
extern word pin_mode_entry; /* 3dae */
extern word pin_direction_entry; /* f774 */

extern word transfer_enter_entry; /* e4a7 */
extern volatile word transfer_done; /* f62a */
extern volatile word transfer_active; /* f62b */
extern volatile word transfer_data[4]; /* f62c */
void exchange_values(word a, word b, word c, word d); /* 3a5f */

#endif
