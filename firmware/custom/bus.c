#include "bus.h"

/* Physical signals are named by the observed mailbox path. */

word peripheral_finish(word limit)
{
    /* The original never decrements limit. A stalled transfer can wait
     * indefinitely. This matching build deliberately preserves that behavior. */
    while (!*completion && limit)
        wait_cycle();
    *(volatile word *)0xe823 = 0;
    bus_busy = 0;
    return !!limit;
}
