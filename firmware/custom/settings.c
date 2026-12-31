#include "settings.h"

/* The power-up event starts the board and the original ROM services.
 * Timer values are in microseconds. */

/* Client records use 15 NVM words per slot. Keep opaque fields unchanged.
 * PR03 writes peer, value, eight opaque words, then subscriptions. */

void link_event_ac0(void *event)
{
    if (!((PairResult *)event)->status) {
        if (close_timer) {
            rom_TimerDelete(close_timer);
            close_timer = 0;
        }
        active_peer = ((PairResult *)event)->peer;
        change_state(4);
    } else if (!close_timer) {
        register void (*callback)(word) = link_timeout;
        close_timer = rom_TimerCreate(120000000UL, 1, callback);
    }
}
