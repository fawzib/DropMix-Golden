#ifndef PR03_INTERFACES_H
#define PR03_INTERFACES_H
#include "board.h"

#include "settings.h"

extern word adv_mode; /* 9365 */
extern word adv_type; /* 9368 */
extern word adv_status; /* 9369 */
extern word adv_flags_size; /* 936b */
extern word adv_flags; /* 936c */
extern word adv_length; /* 9389 */
extern volatile word reply_length; /* 93ad */
extern word adv_bytes[31]; /* 936a */
extern word reply_bytes[31]; /* 938e */
extern word peer_offset; /* 6d60 */
extern word known_peer_a[5]; /* 9534 */
extern word known_peer_b[5]; /* 954a */
extern word peer_flags[2]; /* 6e5a */
extern word input_offset; /* 6d7b */
extern word input_scale; /* 9948 */
extern volatile word input_mask; /* fa95 */
extern volatile word coprocessor_control; /* f80c */
extern volatile word coprocessor_irq; /* f5f5 */
extern volatile word line_a; /* f6c1 */
extern volatile word line_b; /* f6ca */
extern volatile word line_c; /* f72c */
extern word reply_offset; /* 6d83 */
extern word adjustment; /* 6d62 */
extern word adjustment_a; /* 6d63 */
extern word adjustment_b; /* 6d64 */
extern word previous_high; /* 6d68 */
extern dword previous_ticks; /* 6d69 */
extern volatile word radio_pair; /* f106 */
extern volatile word radio_base; /* f000 */
extern volatile word radio_interval; /* f6b0 */
extern volatile word radio_a; /* f00c */
extern volatile word radio_b; /* f00b */
extern volatile word radio_c; /* f001 */
extern volatile word radio_d; /* f053 */
extern word saved_radio_a; /* 9b82 */
extern word saved_radio_b; /* 9b81 */

void pack_time(word *result, word high, dword low); /* 3354 */
void apply_adjustment(word channel); /* 392d */
void set_radio_level(int level); /* 3b7a */
void service_peripheral(void); /* 3c43 */
void forward_link_event(word *payload); /* 04a6 */
word rom____libgatt_lib_db_40(word handle);
word rom____libgatt_lib_db_73(word event, word *data);
word rom____libgatt_lib_db_4148(word channel);
void rom____libgatt_lib_db_4152(word channel, word value);
void rom____libgatt_lib_db_4277(word source, word enabled, Callback handler);
void rom____libgatt_lib_db_4460(word type, word *address);
word rom____libgatt_lib_db_3943(word high, word divisor, dword value);

#endif
