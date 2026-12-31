#ifndef PR03_LINK_H
#define PR03_LINK_H
#include "board.h"
#include "game.h"
#include "display.h"
#include "startup.h"
#include "platform.h"

/* PR03 uses 16-bit words for the fields below. The event headers are
 * retained at their original sizes. Only the fields consumed here are named. */
typedef struct { word status, data[18]; } Advertisement;

typedef struct {
    word state;
    word peer[5], cid, interval, latency, timeout, slot, value, fault;
} LinkState;

typedef struct {
    word interval_min, interval_max, latency, timeout;
} LinkRequest;

typedef struct {
    GameSettings slots[5];
    word count;
} SettingList;

typedef struct {
    word header[9], interval, latency, timeout;
} OpenEvent;

typedef struct {
    word header[3], interval, latency, timeout;
} IntervalEvent;

typedef struct {
    word status, id, value;
} LinkResult;

typedef struct {
    word type;
    LinkResult result;
} LinkEvent;

/* These addresses refer to the original objects. The individual link
 * fields also appear in the structure passed to the fault routines. */
extern const word power_template[2]; /* 64be */
extern const word hex_digits[17]; /* 64c0 */
extern const word changed_range[4]; /* 64e0 */
extern word game_button; /* 65e0 */
extern word changed_pending; /* 6cd9 */
extern word changed_config; /* 6cda */
extern word changed_offset; /* 6cdb */
extern word saved_slot; /* 6cdc */
extern word discovery_ready; /* 6cdd */
extern Advertisement advertisement; /* 6cde */
extern Startup power_up; /* 6d87 */
extern word sleep_timer; /* 6d92 */
extern word event_pending; /* 6d93 */
extern SettingList stored_settings; /* 6d94 */
extern LinkState link_state; /* 6de0 */
extern word peer_address[5]; /* 6de1 */
extern word link_id; /* 6de6 */
extern word link_interval; /* 6de7 */
extern word link_latency; /* 6de8 */
extern word link_timeout_units; /* 6de9 */
extern word current_slot; /* 6dea */
extern word link_value; /* 6deb */
extern word close_timer; /* 6ded */
extern word interval_timer; /* 6dee */
extern word scan_timeout; /* 6def */
extern word link_ready; /* 6df0 */
extern GameSettings active_settings; /* 6df1 */
extern word reboot_requested; /* 6e00 */
extern word press_count; /* 6e01 */
extern word press_timer; /* 6e02 */
extern word idle_timer; /* 6e03 */
extern unsigned long idle_period; /* 6e04 */
extern word inactive; /* 6e06 */
extern word settings_cache[10]; /* 6e07 */
extern word attribute_table[281]; /* 6e63 */

/* ROM services and original entry points outside this file. */
extern word rom_NvmRead(word *buffer, word size, word offset);
extern word rom_NvmWrite(word *buffer, word size, word offset);
extern void rom_BufWriteUint16(word **p, word value);
extern void rom_LsConnectionParamUpdateReq(word *peer, LinkRequest *request);
extern void rom_GattConnectReq(word *peer, word mode_id);
extern word rom_GapSetMode(word a, word b, word c, word d, word e);
extern word rom_GapSetAdvInterval(unsigned long minimum, unsigned long maximum);
extern void rom_GattDisconnectReq(word cid);
extern void reset_button_action(void); /* 07ad */
extern void link_complete(void *event); /* 08ab */
extern void link_connected(void *event); /* 08ec */
extern void link_event_acb(void *event); /* 09c2 */
extern void link_event_ac6(void *event); /* 09d4 */
extern void link_event_ac3(void *event); /* 09e0 */
extern void link_event_ac0(void *event); /* 09ff */
extern void link_event_aca(void *event); /* 0a33 */
extern void ota_read(Access *event); /* 0db0 */
extern void ota_write(Access *event); /* 0ded */
extern word ota_in_range(word handle); /* 0e98 */
extern word write_settings_record(word index, GameSettings *record); /* 0fe4 */
extern word read_settings_record(word index, GameSettings *record); /* 1038 */
extern word init_settings(void); /* 10d9 */
extern word prepare_discovery(word enable, word options); /* 118a */
extern word reader_start(Reader *context); /* 1cb4 */
extern unsigned long __udivhi3(unsigned long dividend, unsigned long divisor); /* b3f1 */

word *get_database(word *size); /* 056d */
void AppProcessSystemEvent(word event, PinEvent *pins); /* 06d7 */
void handle_press(word *press); /* 0727 */
void finish_button_timeout(word timer); /* 0799 */
void link_timeout(word timer); /* 07d9 */
void end_discovery(void); /* 07f4 */
void route_access(Access *event); /* 0836 */
void unsupported_access(Access *event); /* 0898 */
void close_link(void); /* 08bf */
void link_opened(OpenEvent *event); /* 09a1 */
void interval_changed(IntervalEvent *event); /* 09b3 */
void restart_discovery(void); /* 0a2e */
void record_link_value(LinkEvent *event); /* 0a4c */
word acceptable_interval(void); /* 0a5b */
void check_interval(void); /* 0a6b */
void ignore_link_event(void *event); /* 0a86 */
void postpone_interval(word timer); /* 0a89 */
void request_interval(word timer); /* 0a9d */
word AppProcessLmEvent(word event, void *data); /* 0ace */
void restart_idle_timer(void); /* 0b6a */
void idle_timeout(word timer); /* 0b90 */
void clear_link(void); /* 0bdf */
void change_state(word next); /* 0c0c */
void start_game_reader(void); /* 0c85 */
void sleep_expired(word timer); /* 0cff */
void startup_tick(word timer); /* 0d24 */
void schedule_startup(void); /* 0d2d */
void load_changed_config(word *offset); /* 0ea3 */
void indicate_change(void); /* 0edf */
void mark_change(void); /* 0f0e */
word change_enabled(void); /* 0f25 */
void read_changed_config(Access *event); /* 0f35 */
void write_changed_config(Access *event); /* 0f5e */
word service_handle(word handle); /* 0f96 */
word open_settings(void); /* 0fa4 */
void invalidate_cache(void); /* 0fb6 */
word store_settings(word index, GameSettings *record); /* 0fc5 */
word assign_settings(word index, GameSettings *record); /* 0fcc */
word select_slot(word index); /* 1093 */
word load_settings(SettingList *settings); /* 10a5 */
word read_name_number(word *value); /* 111b */
word save_slot(void); /* 1125 */
word load_slot(void); /* 112d */
void reset_cache(void); /* 1137 */
word write_setting(word *data, word count, word offset); /* 1140 */
word load_fault(word *fault); /* 114b */
word save_fault(word *fault); /* 1164 */
void init_fault(LinkState *state); /* 1175 */
void set_fault(LinkState *state, word fault); /* 117d */
word *discovery_flags(void); /* 1187 */
word start_discovery(void); /* 11ad */
void stop_discovery(void); /* 11ba */
word set_discovery_mode(void); /* 11c4 */
word set_advertising_data(void); /* 11ed */
void build_local_name(word *name); /* 1211 */
word advertise_name(void); /* 1270 */
word advertise_tx_power(void); /* 1282 */
word read_local_name(Access *event); /* 12a8 */
void format_hex(word *src, word *dest, word count); /* 12c9 */
word read_battery(Access *event); /* 12fe */
word battery_percent(void); /* 131d */

#endif
