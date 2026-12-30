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

word begin_report(word *out, word size, word command)
{
    reset_report();
    if (size && command != 0xa0) {
        report.command = command;
        report.current = 0;
        report.result = out;
        report.sent = 0;
        report.total = size;
        report.phase = START;
    } else
        report.phase = INVALID;
    return report.phase;
}

word next_packet(void)
{
    word size = 0;
    word prefix = 0x81;
    switch (report.phase) {
    case START:
    case MORE:
        size = make_packet(&prefix);
        break;
    default:
        size = 0;
    }
    return size;
}

word make_packet(word *prefix)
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

void copy_packet(word *out, word size)
{
    word i = 0;
    for (i = 0; i < size; i++) {
        if (!*report.remaining && !select_segment())
            i += size;
        else {
            out[i] = *report.current;
            report.current++;
            *report.remaining = *report.remaining - 1;
            report.sent++;
        }
    }
}

word select_segment(void)
{
    word selected = 0;
    if (report.part[0].length) {
        report.current = report.part[0].data;
        report.remaining = &report.part[0].length;
        selected = 1;
    }
    else if (report.part[1].length) {
        report.current = report.part[1].data;
        report.remaining = &report.part[1].length;
        selected = 1;
    }
    else if (report.part[2].length) {
        report.current = report.part[2].data;
        report.remaining = &report.part[2].length;
        selected = 1;
    }
    else if (report.part[3].length) {
        report.current = report.part[3].data;
        report.remaining = &report.part[3].length;
        selected = 1;
    }
    else if (report.part[4].length) {
        report.current = report.part[4].data;
        report.remaining = &report.part[4].length;
        selected = 1;
    }
    else
        selected = 0;
    return selected;
}

word chunk_length(word *first)
{
    word length = 0;
    word total = report.total;
    if (*first == 1)
        total++;
    if (total <= 18) {
        length = total;
        report.phase = LAST;
    } else if (total - report.sent <= 18) {
        length = total - report.sent;
        report.phase = LAST;
    } else {
        length = 18;
        length |= CONTINUATION;
        report.phase = MORE;
    }
    return length;
}
