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

void set_receiver(register word alternate)
{
    reg = alternate == 1 ? 0x7b : 0x10;
    write_reg(0x2c, &reg);
}

void notify_command(register word *command)
{
    game_notify(command);
}

void scan(register Reader *reader)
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
