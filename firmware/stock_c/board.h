#ifndef PR03_BOARD_H
#define PR03_BOARD_H

/* XAP small model. One word, a pointer and a char each occupy 16 bits.
 * The comments give the PR03 word addresses used by the linker.
 * Functions use program space. Objects use data space. */
typedef unsigned word;

typedef struct {
    word count[5];
    word status[5];
    word slots[5][350];
} Cards;

typedef struct Report Report;

typedef struct {
    word command, mask, result;
    Cards *cards;
    word options[6];
    word timer;
    Report *report;
} Reader;

typedef struct {
    word type, connection, handle, flags, offset, length;
    word *payload;
} Access;

enum { READER_ENABLE = 20, BUTTON_PIN = 15, LIGHT_ENABLE = 12 };
enum { OK = 0xa000, NO_CARDS = 0xa003 };

extern void rom_memset(void *dst, word value, word words);
extern void rom_PioSet(word pin, word value);
extern void rom_PioSetDir(word pin, word output);
extern void rom_PioSetEventMask(unsigned long pins, word edges);
extern void rom_TimeDelayUSec(word delay);
extern void rom_SleepModeChange(word mode);
extern void rom_GattAccessRsp(word cid, word handle, word status, word count, word *data);
extern void rom_TimerDelete(word timer);
extern word rom_TimerCreate(unsigned long micros, _Bool one_shot, void (*callback)(word));
extern void rom_WarmReset(void);

void light_bus(word enabled); /* 138e */
extern word reg; /* 6d0f */
extern word read_reg(word address, word *value); /* 1c03 */
extern word write_reg(word address, const word *value); /* 1bee */
extern void pin_mode(word pin, word mode); /* 3dae */
extern word button_down(void); /* 27ec */
extern void scan_timer(word timer); /* 0cf8 */
extern word send(word *data, word length, word sync); /* 13f2 */
extern void unpack_record(word *data, word length); /* 145a */
extern word bus_busy; /* 6e12 */
word exchange_reader(word *data, word length, word sync); /* 1425 */
word *read_reg_0d(void); /* 19d0 */
word reader_error_flag(void); /* 19d9 */
word *read_fifo_length(void); /* 19e9 */
void drive_reader(word enabled); /* 1b40 */
void set_receiver(word alternate); /* 1c21 */
void read_fifo(word *buffer, word count); /* 1c33 */

void scan_slots(word mask, Cards *cards, word *options, word detailed); /* 15a4 */
void game_notify(word *command); /* 0803 */
void schedule_scan(word delay, word enable); /* 0cd6 */
/* Some factory callers also pass the old timer in a stack slot. */
void schedule_with_timer(word delay, word enable, word timer); /* 0cd6 */
void clear_counts(Reader *reader); /* 1cd5 */
void reader_dispatch(Reader *reader); /* 1d27 */
void clear_slot_status(Cards *cards); /* 1d5e */
void notify_command(word *command); /* 1d70 */
word status_a4(Reader *reader); /* 1d76 */
word status_a5(Reader *reader); /* 1d85 */
word any_cards(Reader *reader); /* 1d94 */
word detailed_scan(Reader *reader); /* 1dbe */
word ordinary_scan(Reader *reader); /* 1dd0 */
void start_scan(Reader *reader); /* 1de1 */
void arm_scan(Reader *reader); /* 1df2 */
void scan(Reader *reader); /* 1e08 */
extern word last_command; /* 6d14 */
extern word scan_timer_id; /* 65de */

#endif
