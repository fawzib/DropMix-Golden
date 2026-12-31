#include "board.h"

/* The three register queries share the original staging word. A returned
 * pointer is valid only until the next operation using that word. */
word *read_reg_0d(void)
{
    read_reg(0x0d, &reg);
    return &reg;
}

word *read_fifo_length(void)
{
    read_reg(4, &reg);
    return &reg;
}

void drive_reader(word enabled)
{
    /* Both original paths drive the same level. */
    if (enabled == 1)
        rom_PioSet(READER_ENABLE, 0);
    else
        rom_PioSet(READER_ENABLE, 0);
}

void set_receiver(word alternate)
{
    reg = alternate == 1 ? 0x7b : 0x10;
    write_reg(0x2c, &reg);
}

word exchange_reader(word *data, word length, word sync)
{
    if (!bus_busy) {
        send(data, length, sync);
        unpack_record(data, length);
        return 1;
    }
    return 0;
}

void read_fifo(word *buffer, word count)
{
    /* Include the leading register command in the transfer length. */
    rom_memset(buffer, 0x0b, count + 1);
    exchange_reader(buffer, count + 1, 1);
}

/* The factory code clears each slot separately. The counts, five status
 * codes and the five 350-word card stacks occupy one shared record. */
void clear_counts(Reader *reader)
{
    reader->cards->count[0] = 0;
    reader->cards->count[1] = 0;
    reader->cards->count[2] = 0;
    reader->cards->count[3] = 0;
    reader->cards->count[4] = 0;
    rom_memset((word *)reader->cards + 10, 0, 350);
    rom_memset((word *)reader->cards + 360, 0, 350);
    rom_memset((word *)reader->cards + 710, 0, 350);
    rom_memset((word *)reader->cards + 1060, 0, 350);
    rom_memset((word *)reader->cards + 1410, 0, 350);
}

void clear_slot_status(Cards *cards)
{
    cards->status[0] = 0;
    cards->status[1] = 0;
    cards->status[2] = 0;
    cards->status[3] = 0;
    cards->status[4] = 0;
}

void notify_command(word *command)
{
    game_notify(command);
}

word status_a4(Reader *reader)
{
    if (any_cards(reader) == 1)
        return OK;
    return NO_CARDS;
}

word status_a5(Reader *reader)
{
    if (any_cards(reader) == 1)
        return OK;
    return NO_CARDS;
}

word any_cards(Reader *reader)
{
    if ((reader->cards->count[0] || reader->cards->count[1] ||
            reader->cards->count[2] || reader->cards->count[3] ||
            reader->cards->count[4]) > 0)
        return 1;
    return 0;
}

word detailed_scan(Reader *reader)
{
    scan_slots(reader->mask, reader->cards, reader->options, 1);
    return OK;
}

word ordinary_scan(Reader *reader)
{
    scan_slots(reader->mask, reader->cards, 0, 0);
    return OK;
}

void start_scan(Reader *reader)
{
    scan_slots(reader->mask, reader->cards, 0, 0);
    arm_scan(reader);
}

void arm_scan(Reader *reader)
{
    if (!reader->timer)
        schedule_with_timer(500, 0, reader->timer);
    schedule_with_timer(500, 1, 0);
}

void scan(Reader *reader)
{
    reader->timer = 0;
    reader_dispatch(reader);
}

void reader_dispatch(Reader *reader)
{
    clear_slot_status(reader->cards);
    last_command = reader->command;
    switch (reader->command) {
    case 0xa1: start_scan(reader); break;
    case 0xa3: ordinary_scan(reader); break;
    case 0xa4: status_a4(reader); reader->command = 0xa2; break;
    case 0xa5: status_a5(reader); reader->command = 0xa2; break;
    case 0xa6: detailed_scan(reader); reader->command = 0xa2; break;
    }
    notify_command(&last_command);
}

word reader_error_flag(void)
{
    read_reg(0x0a, &reg);
    return !!(reg & 0x10);
}
