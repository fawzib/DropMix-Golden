#include "game.h"

enum { START = 2, MORE = 3, LAST = 4, INVALID = 5, CONTINUATION = 0x80 };

Report *descriptor(void)
{
    return &report;
}

/* Keep the PR03 entries. Their sole callers now initialize the report
 * directly so neither zero-frame entry needs stack space or a call. */
void reset_report(void)
{
}

void clear_segments(void)
{
}
