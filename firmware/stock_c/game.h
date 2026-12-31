#ifndef PR03_GAME_H
#define PR03_GAME_H
#include "board.h"

typedef struct {
    word *data;
    word length;
} Segment;

struct Report {
    word state;
    word *current;
    word total, sent;
    Segment part[5];
    word *result;
    word command;
    word *remaining;
    word phase;
};

extern Reader scan_context; /* 65d4 */
extern Cards scan_buffer; /* 65e1 */
extern word slot_index; /* 6d15 */
typedef struct { word size, count; } Totals;
extern Totals totals; /* 6d16 */
#define report_size totals.size
#define card_count totals.count

extern word print_words[2]; /* 6d1c */
#define print_mix print_words[0]
#define print_id print_words[1]
extern word print_index; /* 6d1e */
extern Report report; /* 6d37 */
extern word game_state; /* 6de0 */
extern word result_code; /* 6e17 */
extern word connection; /* 6e18 */
extern word opcode; /* 6e19 */
extern word status_enabled; /* 6e1a */
extern word report_enabled; /* 6e1b */
extern word button_enabled; /* 6e1c */
extern word packet_size; /* 6e1e */
extern word packet[20]; /* 6e1f */
extern word notify_value; /* 6e33 */
extern word status_bytes[12]; /* 6e34 */
extern word pending_handle; /* 6e40 */
extern word retry_timer; /* 6e41 */
extern word acknowledged; /* 6e42 */
extern word pending_size; /* 6e43 */
extern word *pending_data; /* 6e44 */
extern word retries; /* 6e45 */
extern word button_queue[5]; /* 6e46 */
extern word queued; /* 6e4a */
extern word reply_byte; /* 6d19 */
extern word cccd[2]; /* 6d1a */
extern word handled; /* 6d18 */
extern void rom_memcpy(void *to, const void *from, word count);
extern void rom_GattCharValueIndication(word cid, word handle, word count, word *data);
void game_parse(word *buffer, word length); /* 0629 */
void handle_ack(Access *event); /* 0bd3 */
void set_retry_timer(word *timer, word enabled); /* 0cae */
void ack_timeout(word timer); /* 0ccf */
void open_game(word *cid, word flags); /* 1e11 */
/* The four fields are serialized separately, in a different order from RAM. */
typedef struct {
    word peer[5], opaque[8], value, subscriptions;
} GameSettings;
void restore_subscriptions(GameSettings *settings); /* 1e3d */
word game_read(Access *event); /* 1e67 */
void get_button(Access *event); /* 1eac */
void get_command(Access *event); /* 1ec1 */
word get_report_cccd(Access *event); /* 1ed6 */
word get_status_cccd(Access *event); /* 1ef9 */
word get_button_cccd(Access *event); /* 1f1c */
void incoming(Access *event); /* 2068 */
void set_result(word *code, Reader *reader, word empty); /* 2076 */
void send_status(word notify); /* 20fe */
word send_report(word notify); /* 211e */
word report_prints(Reader *reader); /* 2148 */
void compact_prints(word *count, word *data); /* 2288 */
word report_records(Reader *reader); /* 22c6 */
word report_detail(Reader *reader); /* 23e7 */
word report_counts(Reader *reader); /* 2501 */
void combine_prints(word *data, word *result, word count); /* 25cd */
void queue_button(word *state); /* 2631 */
void send_button(void); /* 2649 */
void shift_queue(void); /* 2663 */
void indicate(word handle, word length, word *value); /* 267a */
void repeat_indication(void); /* 2696 */
void acknowledge(word handle, word success); /* 26b1 */
void reset_report(void); /* 28c7 */
void prepare_report(void); /* 28df */
void clear_segments(void); /* 28f3 */
word begin_report(word *out, word size, word command); /* 2912 */
word next_packet(void); /* 2935 */
word make_packet(word *prefix); /* 2949 */
void copy_packet(word *out, word size); /* 2984 */
word select_segment(void); /* 29bb */
Report *descriptor(void); /* 2a0d */
word chunk_length(word *first); /* 2a10 */

extern word settings_dirty; /* 6e1d */
word *pending_settings(void); /* 1e64 */
word game_write(Access *event, GameSettings *settings); /* 1f3f */
void report_command(Access *event); /* 2038 */
void on_game_lights(Access *event); /* 06ab */
word rom_BufReadUint16(word **data);
#endif
