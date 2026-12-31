#include "game.h"

enum { START = 2, MORE = 3, LAST = 4, INVALID = 5, CONTINUATION = 0x80 };

Report *descriptor(void)
{
    return &report;
}

void reset_report(void)
{
    report.state = 0x802;
    report.current = 0;
    report.result = 0;
    report.sent = 0;
    report.total = 0;
    report.command = 0xa0;
    report.phase = 1;
}

void clear_segments(void)
{
    report.part[0].data = 0;
    report.part[0].length = 0;
    report.part[1].data = 0;
    report.part[1].length = 0;
    report.part[2].data = 0;
    report.part[2].length = 0;
    report.part[3].data = 0;
    report.part[3].length = 0;
    report.part[4].data = 0;
    report.part[4].length = 0;
}

void prepare_report(void)
{
    report.state = 0x803;
    report.sent = 0;
    report.total = 0;
    report.command = 0xa0;
    report.phase = 1;
    clear_segments();
}

word make_packet(register word *prefix)
{
    word first;
    word *out = report.result;
    word length;
    *out = *prefix;
    out++;
    first = report.phase == START;
    length = chunk_length(&first);
    *out = length;
    out++;
    if (first == 1) {
        *out = report.command;
        out++;
        select_segment();
    }
    copy_packet(out, (length & ~CONTINUATION) - first);
    return (length & ~CONTINUATION) + 2;
}
