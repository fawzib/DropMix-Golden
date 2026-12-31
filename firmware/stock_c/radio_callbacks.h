#ifndef PR03_RADIO_CALLBACKS_H
#define PR03_RADIO_CALLBACKS_H
#include "radio.h"
#include "ports.h"

/* A05 invokes these hooks with AL/AH and a ROM stack window starting
 * at the caller's Y. Unused words retain their exact positions. */
typedef struct { word skip, resume; } RadioWindow;
typedef struct { word skip[33]; int level; } PowerWindow;
typedef struct { word kind, revision; } VersionReply;
typedef struct { word skip[4]; VersionReply *reply; } RevisionWindow;
typedef struct {
    word resume;
    word unused[2];
    volatile word mode_id;
    word reserved[45];
    volatile word busy;
    volatile word scale;
    volatile word setting;
} TrimWindow;
typedef struct {
    word reserved[2];
    word port;
    word unused, resume;
} TimerWindow;
typedef struct { word data[98]; volatile word timer; } TimerEntry;

extern volatile word radio_setup; /* f00f */
extern volatile word radio_tune; /* f01d */
extern word default_profile; /* 9f96 */
extern word port_active; /* 6e5f */

void configure_radio_window(word a, word b, RadioWindow frame); /* 3b1a */
void apply_power_window(word a, word b, volatile PowerWindow frame); /* 3be3 */
void set_revision_reply(word a, word b, RevisionWindow frame); /* 3921 */
void adjust_radio_window(word a, word b, TrimWindow frame); /* 3b2b */
void cancel_port_timer(word a, word b, volatile TimerWindow frame); /* 335c */

#endif
