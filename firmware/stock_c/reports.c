#include "game.h"

/* PR03 stores each accepted card in ten words. The print number occupies
 * positions two and three. The compact A5 response reuses the same buffer. */
void compact_prints(word *count, word *data)
{
    word i = 0;
    for (i = 0; i < *count * 2; i++) {
        data[2 * i] = data[10 * i + 2];
        data[2 * i + 1] = data[10 * i + 3];
    }
}

void combine_prints(word *data, word *result, word count)
{
    print_mix = 0;
    if (count && count < 128) {
        for (print_index = 0; print_index < count; print_index++) {
            print_id = 0;
            print_id = data[10 * print_index + 2];
            print_id <<= 8;
            print_id = print_id | (data[10 * print_index + 3] & 255);
            print_mix ^= print_id;
        }
        result[0] = print_mix >> 8;
        result[1] = print_mix;
    } else {
        result[0] = 0;
        result[1] = 0;
    }
}

/* The stock switch arms have constant offsets. Keep each case visible
 * to the compiler so it can reproduce the original five-entry tables. */
#define COUNT_SLOT(n) \
    case n: \
        packet[index] = reader->cards->count[n]; \
        combine_prints((word *)reader->cards + 10 + 350 * (n), \
                       &packet[8 + 2 * (n)], reader->cards->count[n]); \
        break

word report_counts(Reader *reader)
{
    word index = 0;
    packet[index] = 0x81;
    index++;
    packet[index] = 16;
    index++;
    packet[index] = 0xa3;
    index++;
    for (slot_index = 0; slot_index < 5; slot_index++) {
        if ((1 << slot_index) & reader->mask) {
            switch (slot_index) {
            COUNT_SLOT(0);
            COUNT_SLOT(1);
            COUNT_SLOT(2);
            COUNT_SLOT(3);
            COUNT_SLOT(4);
            default: packet[index] = 255;
            }
        } else
            packet[index] = 255;
        index++;
    }
    packet_size = 18;
    send_report(1);
    set_result(&reader->result, reader, 0);
    return 0;
}

#define PRINT_SLOT(n) \
    case n: \
        if (reader->cards->count[n] < 128) { \
            card_count = card_count + reader->cards->count[n]; \
            reader->report->part[n].length = reader->cards->count[n] * 2; \
            reader->report->part[n].data = reader->cards->slots[n]; \
            compact_prints(&reader->cards->count[n], (word *)reader->cards + 10 + 350 * (n)); \
        } \
        break

#define RECORD_SLOT(n) \
    case n: \
        if (reader->cards->count[n] < 128) { \
            card_count = card_count + reader->cards->count[n]; \
            reader->report->part[n].length = reader->cards->count[n] * 10; \
            reader->report->part[n].data = reader->cards->slots[n]; \
        } \
        break

#define DETAIL_SLOT(n) \
    case n: \
        if (reader->cards->count[n] && reader->cards->count[n] < 128) { \
            report_size = 32; \
            reader->report->part[n].length = 32; \
            reader->report->part[n].data = reader->cards->slots[n]; \
        } \
        break

word report_prints(Reader *reader)
{
    slot_index = 0;
    report_size = 0;
    card_count = 0;
    prepare_report();
    for (slot_index = 0; slot_index < 5; slot_index++) {
        if ((1 << slot_index) & reader->mask) {
            switch (slot_index) {
            PRINT_SLOT(0);
            PRINT_SLOT(1);
            PRINT_SLOT(2);
            PRINT_SLOT(3);
            PRINT_SLOT(4);
            }
        }
    }
    if (card_count) {
        report_size = report_size + 2 * card_count;
        if (begin_report(packet, report_size, 0xa5) == 2) {
            packet_size = next_packet();
            set_result(&reader->result, reader, 0);
            send_report(1);
            return 0;
        }
        return 0x802;
    }
    return NO_CARDS;
}

word report_records(Reader *reader)
{
    slot_index = 0;
    report_size = 0;
    card_count = 0;
    prepare_report();
    for (slot_index = 0; slot_index < 5; slot_index++) {
        if ((1 << slot_index) & reader->mask) {
            switch (slot_index) {
            RECORD_SLOT(0);
            RECORD_SLOT(1);
            RECORD_SLOT(2);
            RECORD_SLOT(3);
            RECORD_SLOT(4);
            }
        }
    }
    if (card_count) {
        report_size = report_size + 10 * card_count;
        if (begin_report(packet, report_size, 0xa4) == 2) {
            packet_size = next_packet();
            set_result(&reader->result, reader, 0);
            send_report(1);
            return 0;
        }
        return 0x802;
    }
    return NO_CARDS;
}

word report_detail(Reader *reader)
{
    prepare_report();
    report_size = 0;
    for (slot_index = 0; slot_index < 5; slot_index++) {
        if ((1 << slot_index) & reader->mask) {
            switch (slot_index) {
            DETAIL_SLOT(0);
            DETAIL_SLOT(1);
            DETAIL_SLOT(2);
            DETAIL_SLOT(3);
            DETAIL_SLOT(4);
            }
        }
    }
    if (report_size) {
        if (begin_report(packet, report_size, 0xa6) == 2) {
            packet_size = next_packet();
            set_result(&reader->result, reader, 0);
            send_report(1);
            return 0;
        }
        return 0x802;
    }
    report_size = 2;
    reader->report->part[0].length = 2;
    reader->result = 0xe001;
    reader->cards->slots[0][0] = 0xe0;
    reader->cards->slots[0][1] = 0xe001;
    reader->report->part[0].data = reader->cards->slots[0];
    if (begin_report(packet, report_size, 0xa6) == 2) {
        packet_size = next_packet();
        set_result(&reader->result, reader, 0);
        send_report(1);
        return 0xe001;
    }
    return 0x802;
}
