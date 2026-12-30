#ifndef PR03_BUS_H
#define PR03_BUS_H
#include "board.h"

extern word irq; /* 6cf1 */
extern word read_request[2]; /* 6cef */
extern word tx[6]; /* 6cf2 */
extern word fifo[15]; /* 6cf8 */
extern word antenna_index; /* 6d10 */
/* One cycle in the factory wait loop. GCC 4.3 for XAP has no nop builtin. */
#define wait_cycle() __asm__ volatile ("nop")
extern volatile word *completion; /* 6f7c */
extern word *const tx_box; /* 64e4 */
extern word *const rx_box; /* 64e5 */
extern word low_byte; /* 6e11 */
extern word high_byte; /* 6e13 */
extern word rx_index; /* 6e14 */
extern word transfer_limit; /* 6e15 */
extern word byte_index; /* 6e16 */
typedef struct {
    word rounds, max_retries, retries, count, index, result, handle, collision;
} Inventory;
extern Inventory inventory; /* 6d07 */
void peripheral_enable(void); /* 3c2f */
void peripheral_disable(void); /* 3c33 */
void peripheral_start(void); /* 3c86 */
void peripheral_unpack(word *data, word length); /* 14c2 */
word request_transfer(void); /* 1507 */
word peripheral_finish(word limit); /* 1518 */
void peripheral_pack(word *data, word length); /* 1532 */
word reply_handle(void); /* 1584 */
word receive(word *address, word *data, word length, word sync); /* 143b */
void clear_irq(void); /* 1a36 */
void enable_bit(void); /* 1a8c */
void select_antenna(word slot); /* 1c8e */
void prepare_scan(void); /* 1a0a */
void field(word enabled); /* 1a71 */
void delay_ticks(word ticks); /* 1bdc */
word wait_pin(word ticks); /* 1bc1 */
word scan_slot(word *mask, word *count, word *data, word *options, word detailed); /* 1643 */
word detail_if_selected(word *data, word *handle, word *id, word *target); /* 1784 */
void align_bits(word *data, word size); /* 1810 */
word read_detail(word *handle); /* 1836 */
word request_handle(word *handle); /* 18b2 */
word inventory_round(word slots); /* 1906 */
void next_slot(void); /* 1994 */
word check_bits(word *bytes, word length); /* 1b51 */
void rom_PioSetModes(unsigned long mask, word type);
void rom_PioSetDirs(unsigned long mask, unsigned long output);
void rom_PioSetPullModes(unsigned long mask, word type);
void set_peripheral_mode(word state); /* 3c37 */
void load_peripheral(word header); /* 3c95 */
word setup_peripheral(void); /* 13c4 */

#endif
