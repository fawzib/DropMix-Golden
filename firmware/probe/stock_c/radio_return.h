#ifndef PR03_RADIO_RETURN_H
#define PR03_RADIO_RETURN_H
#include "radio.h"

/* Register arguments precede each caller-owned A05 stack window. */
typedef struct { word reserved[17], state, resume; } RadioStateWindow;
typedef struct { word mode_id, resume; } ModeWindow;
extern word trim_group; /* 9f9d */
extern word active_mode; /* 9515 */
extern word trim_sets[2][6]; /* 9516 */
extern volatile word mode_control; /* f035 */

/* These A05 exits leave the caller's window as well as the hook. */
#ifndef PR03_ROM_RETURN_19
#define PR03_ROM_RETURN_19
extern void rom_return_19(void);
#endif
#ifndef PR03_ROM_RETURN_2
#define PR03_ROM_RETURN_2
extern void rom_return_2(void);
#endif

void radio_state_done(word a, word b, volatile RadioStateWindow frame); /* 4391 */
void select_radio_trim(word a, word b, volatile ModeWindow frame); /* 4408 */

#endif
