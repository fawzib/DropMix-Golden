#ifndef PR03_PLATFORM_H
#define PR03_PLATFORM_H
#include "board.h"

#include "support.h"

typedef void (*Callback)(void);
extern word conflict_flag; /* 6d80 */
extern word radio_buffer_a; /* 9b86 */
extern word radio_buffer_b; /* 9ba6 */
extern volatile word radio_control; /* f02a */
extern volatile word radio_start; /* f689 */
extern volatile word radio_end; /* f68a */
extern volatile word radio_mode; /* f224 */
extern volatile word register_gate; /* f942 */
extern volatile word reset_flags; /* f72b */
extern volatile word trigger_line; /* f679 */
extern volatile word latch_a; /* f634 */
extern volatile word latch_b; /* f633 */
extern volatile word selected_port; /* f63c */
extern word active_channel; /* 9527 */
extern volatile word signal_control; /* f112 */
extern volatile word signal_options; /* f09f */
extern volatile word signal_period; /* f0f7 */
extern volatile word signal_low; /* f032 */
extern volatile word signal_high; /* f031 */
extern word build_number; /* 656c */
extern word first_bss[]; /* 658c */
extern word application_state; /* 6f82 */
extern word system_timer; /* 946e */
extern word timer_offset; /* 6d61 */

void rom____libgatt_lib_db_4276(void);
void rom____libgatt_lib_db_4283(void);
void rom____libgatt_lib_db_4323(Callback entry);
void rom____libgatt_lib_db_4322(void (*entry)(word));
void rom____libgatt_lib_db_4324(Callback entry);
void rom____libgatt_lib_db_4366(Callback entry);
void rom____libgatt_lib_db_4492(word version);
void rom_installAppProcessLmEvent(Callback handler);
word rom_IdGetRomBuild(void);
void rom_fault(word number);
void rom____libgatt_lib_db_4122(word address, word value, word mask);
unsigned long rom____libgatt_lib_db_4120(word address);
word rom____libgatt_lib_db_4119(word address);
void rom____libgatt_lib_db_4178(void);
void rom____libgatt_lib_db_4443(word enabled);
void rom____libgatt_lib_db_4181(void);
void rom____libgatt_lib_db_4180(word ticks);
word rom_LsStoreAdvScanData_A05(word length, word *data, word is_scan);
void rom____libgatt_lib_db_3959(word (*link)(word, word *), word (*data)(word, word *, word, word));
word rom_NvmConfigureI2cEeprom_A05(void);
extern Callback nvm_open; /* 94fc */
extern Callback nvm_reopen; /* 94fb */
extern Callback nvm_read_callback; /* 94f8 */
extern Callback nvm_write_callback; /* 94f9 */
extern Callback nvm_fill_callback; /* 94fa */

void on_reset(void); /* 0576 */
void on_init(word reason); /* 0580 */
void on_system(void); /* 06d7 */
void on_link(void); /* 0ace */
word refresh_advertising(void); /* 32c5 */
word store_advertising(word length, word *data, word is_scan); /* 3316 */
void initialize_stack(void); /* 332f */
word port_ready(word port); /* 3a86 */
word active_port_ready(void); /* 3aa5 */
void write_port(word address, word value, word mask); /* 3aa8 */
typedef unsigned long dword;
dword read_long_port(word address); /* 3ab9 */
word read_port(word address); /* 3aca */
void wait_port(word port); /* 3ad9 */
void radio_defaults(void); /* 3afd */
void ram_app_init(void); /* 3bf6 */
word nvm_install(void); /* 3cd3 */
void register_link_callbacks(void); /* 3fa4 */
word filter_event(word event, word *data); /* 3faa */
word filter_data(word cid, word *data, word count, word flags); /* 3ffc */
void reset_peripherals(void); /* 430d */

#endif
