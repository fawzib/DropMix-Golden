#ifndef PR03_SDK_H
#define PR03_SDK_H
#include "board.h"

#include "events.h"
#include "port_update.h"

typedef struct { word field[8]; } ClientFields;
typedef struct { word type, a, b; } ShortEvent;
typedef void (*ClientNotice)(word, word);
typedef void (*ClientRequest)(word, ClientFields *);
typedef void (*ClientReply)(word, word, word *);
typedef struct { word channel, rest[21]; } ClientChannel;

extern ClientFields client_fields; /* 658c */
extern word request_pending; /* 6594 */
extern volatile word client_offset; /* 6595 */
extern word attempts; /* 6596 */
extern word event_offset; /* 6597 */
extern word pending_handle_id; /* 6e5c */
extern ClientReply reply_callback; /* 6e5d */
extern ClientRequest request_callback; /* 6e5e */
/* The A05 sm_ram.o relocations refer to three optional weak hooks.
 * PR03 leaves all three unresolved, so the linked addresses are zero. */
extern void recall_client(void) __attribute__((weak)); /* 0000 */
extern void request_client_data(word, ClientFields *) __attribute__((weak)); /* 0000 */
extern void notify_client_data(word, word, word *) __attribute__((weak)); /* 0000 */
extern Callback channel_callback; /* 9736 */
extern ClientRequest status_callback; /* 9737 */
extern ClientNotice notice_callback; /* 9738 */
extern word client_mode; /* 9366 */
extern word client_limit; /* 9367 */
extern volatile word retry_wait; /* 9446 */
extern ClientChannel client_channels[2]; /* 952e */

ShortEvent *rom____libgatt_lib_db_3960(word event, word size);
void rom____libgatt_lib_db_3964(ShortEvent *event);
void rom____libgatt_lib_db_471(word handle, word code, ClientFields *fields);
word rom____libgatt_lib_db_363(word handle);
void rom____libgatt_lib_db_4098(word channel);
void rom____libgatt_lib_db_468(word index);
word rom_SMRequestSecurityLevel_A05(word *address);
void post_client_request(word handle, ClientFields *fields); /* 02ff */
void set_client_features(word channel, word status, word notice, word request, word reply); /* 0335 */
void set_distribution(word enabled); /* 0353 */
void post_client_notice(word handle, word value); /* 0375 */
void finish_link_event(word type, word *payload); /* 055e */

typedef struct { word spare[3], status; } RetryWindow;
typedef struct { word first[5], channel, mask, rest[35], timer; } ClientRecord;
typedef struct { word first[2]; ClientRecord *record; } ModeFrame;
typedef struct { word first[9]; ClientRecord *record; } SelectionFrame;
typedef struct { word first[2]; ClientRecord *record; word event, resume; } NoticeFrame;
void count_attempts(word a, word b, volatile RetryWindow frame); /* 0387 */
void expire_client(word id); /* 03fa */
void clear_channel(word a, word b, volatile ModeFrame frame); /* 0417 */
void update_selection(word a, word b, volatile SelectionFrame frame); /* 0421 */
void complete_notice(word a, word b, volatile NoticeFrame frame); /* 0430 */

#define client_service(type, address) ((type)(client_offset + (address)))
typedef void (*SendEvent)(ShortEvent *);
typedef ShortEvent *(*Allocate)(word, word);
typedef word (*SelectChannel)(word);
typedef void (*CloseChannel)(word);
typedef word (*StartTimer)(dword, word, void (*)(word));

#endif
