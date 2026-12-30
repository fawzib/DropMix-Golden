#ifndef PR03_SUPPORT_H
#define PR03_SUPPORT_H
#include "board.h"

#include "startup.h"
#include "bus.h"

extern word shared_base; /* 6d57 */
extern word saved_0; /* 6d59 */
extern word saved_1; /* 6d5a */
extern word saved_2; /* 6d5b */
extern word saved_3; /* 6d5c */
extern word *power_profile; /* 6d67 */
extern word write_address; /* 6f84 */
extern word nvm_start; /* 9fb8 */
extern word nvm_words; /* 9fb9 */
extern word i2c_pull; /* 9fc3 */
extern word interface_revision; /* 9fce */
extern word fill_buffer[16]; /* 6d6b */
extern volatile word peripheral_run; /* f67f */
extern volatile word peripheral_control; /* fa8e */
extern volatile word pwm_mode; /* f6e4 */
extern volatile word setting_a; /* f856 */
extern volatile word setting_b; /* f056 */
extern volatile word setting_c; /* f637 */
extern volatile word core_0; /* f6f5 */
extern volatile word core_1; /* f635 */
extern volatile word trim_a; /* f227 */
extern volatile word trim_b; /* f228 */
extern word signal_state[4]; /* 6d7c */

void remember_fields(word a, word b, word c, word d); /* 301c */
void reset_system(void); /* 3027 */
word read_checked(word address, word *value); /* 302a */
word load_version(word *version); /* 3049 */
word load_app(word *application); /* 304f */
word read_legacy(word *record); /* 3053 */
word find_settings(void); /* 305d */
word current_app(void); /* 30ae */
word storage_ready(word a, word b); /* 321a */
void set_storage_power(word active); /* 321c */
word storage_write(word address, word bank, word size, word *data); /* 3232 */
word storage_read(word address, word bank, word size, word *data); /* 3246 */
void setup_storage(word enable, word level, word pin); /* 3253 */
word rom_I2cEepromRead(word device, word offset, word wide, word bytes, word *data);
word rom_I2cEepromWrite(word device, word offset, word wide, word bytes, word *data);
void rom_I2cEnable(word enabled);
void rom_I2cInit(word scl, word sda, word speed, word flags);
void rom_I2cConfigClock(word low, word high);
void rom_PioSetI2CPullMode(word pull);
void rom_PioSetMode_A05(word pin, word mode_id);
word rom_PioConfigPWM_A05(word channel, word mode_id, word a, word b, word c, word d, word e, word f, word g);
void rom_GattCancelConnectReq_A05(void);
word rom_LsStartStopAdvertise_A05(word start, word type, word filter);
void reset_pending(void); /* 32b7 */
word set_advertising(word start, word type, word filter); /* 3324 */
void cancel_connect(void); /* 334e */
void save_settings(word *values); /* 3ae0 */
void apply_settings(word *values); /* 3aec */
word get_power_level(void); /* 3af8 */
void setup_trim(void); /* 3bed */
void configure_core(void); /* 3c27 */
word write_nvm(word *data, word count, word index); /* 3cec */
word fill_nvm(void); /* 3d02 */
word read_nvm(word *data, word count, word index); /* 3d28 */
void close_i2c(void); /* 3d3e */
word get_interface_revision(void); /* 3db9 */
void refresh_signal(void); /* 3dbc */
void program_signal(word ticks); /* 3e09 */
word sample_input(word channel); /* 3f7d */
word rom____libgatt_lib_db_4519(word channel);

#endif
