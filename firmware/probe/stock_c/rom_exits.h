#ifndef PR03_ROM_EXITS_H
#define PR03_ROM_EXITS_H
#include "adv_callbacks.h"
#include "sdk_callbacks.h"
#include "sdk.h"

/* The callbacks below run inside the A05 ROM calling convention.
 * An early ROM exit discards the stated extra caller words. */
#ifndef PR03_ROM_RETURN_10
#define PR03_ROM_RETURN_10
extern void rom_return_10(word result);
#endif
#ifndef PR03_ROM_RETURN_7
#define PR03_ROM_RETURN_7
extern void rom_return_7(word result);
#endif
#ifndef PR03_ROM_RETURN_11
#define PR03_ROM_RETURN_11
extern void rom_return_11(word result);
#endif
#ifndef PR03_ROM_RETURN_3
#define PR03_ROM_RETURN_3
extern void rom_return_3(void);
#endif
#ifndef PR03_ROM_RETURN_8
#define PR03_ROM_RETURN_8
extern void rom_return_8(word result);
#endif
#ifndef PR03_ROM_RETURN_14
#define PR03_ROM_RETURN_14
extern void rom_return_14(word result);
#endif

typedef struct { word prior[9], kind; } LinkModeWindow;
typedef struct { word kind, event; } EventWindow;
typedef struct { word prior[7], resume; } AdvertResult;
typedef struct {
    word prior[6];
    dword delay;
    word resume, other, callback;
} TimeoutWindow;

extern word interface_offset; /* 6d82 */
extern word event_data[]; /* 9474 */
extern volatile word timeout_offset; /* 6d84 */
extern word timeout_units; /* 6fd1 */
extern word timeout_id; /* 9470 */
word rom____libgatt_lib_db_4084(void);

void resume_advertising(word a, word b, word caller); /* 330b */
void check_link_mode(void); /* 3fda */
void choose_port_mode(word a, word b, volatile LinkModeWindow frame); /* 3fea */
void handle_event_six(word a, word b, volatile EventWindow frame); /* 401a */
void finish_advertisement(word a, word b, volatile AdvertResult frame); /* 4259 */
void configure_timeout(word a, word b, volatile TimeoutWindow frame); /* 42c4 */

#endif
