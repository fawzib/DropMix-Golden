#include "io.h"

/* PR03 starts execution at the reset vector. The second vector enters
 * the host interrupt directly. Neither vector pushes a return address. */
void reset_vector(void)
{
    initialize();
}

void external_interrupt(void)
{
    handle_request();
}

void initialize(void)
{
    port0 = 0xff;
    port1 = 0xff;
    port2 = 0xff;
    port3 = 0xff;

    /* The selection is constant in PR03. Both setup sequences are present. */
    value = 0x80;
    if (value == 0x80) {
        setup = 0xa0;
        control = 8;
        control = 1;
    } else {
        setup = 0x80;
        setup = 0x20;
        control = 8;
        control = 1;
    }

    rx = receive;
    tx = transmit;
    saved_rx = 0;
    space = WINDOW;
    complete = 0;
    complete_high = 0;
    length = 0;
    length_high = 0;
    clock_pin = 0;
    device = READER;
    edge_trigger = 1;
    pending = 0;
    interrupt_mask = 0x81;
    for (;;) {}
}

void handle_request(void)
{
    reader_select = 1;
    other_select = 1;
    rx = transmit + MODE_INDEX;
    if (*rx == SPECIAL) {
        device = READER;
        special();
    } else {
        device = READER;
        value = length;
        if (value != 0) {
            tx = transmit;
            rx = receive;
            remaining = value;
            transfer();
        }
    }

    serial_out = 1;
    reader_select = 1;
    complete = 1;
    host_signal = 1;
    host_signal = 0;
    while (complete != 0) {}
}

static inline void pause_bus(byte ticks)
{
    delay = ticks;
    do {} while (--delay);
}

void transfer(void)
{
    space = WINDOW;
    saved_rx = rx;
    rx = transmit + MODE_INDEX;
    if (*rx == OTHER_BUS) {
        other_select = 0;
        device = OTHER;
        pause_bus(DELAY);
    } else {
        reader_select = 0;
    }
    rx = saved_rx;

    do {
        /* Bit 8 goes to the wire. After eight clocks the low octet
         * contains only the incoming samples, most significant first. */
        bits = 8;
        shift = *tx << 1;
        do {
            clock_pin = 0;
            serial_out = (shift >> 8) & 1;
            wait_cycles(4);
            clock_pin = 1;
            shift = (shift << 1) | serial_in;
        } while (--bits);
        *rx = shift;
        clock_pin = 0;
        pause_bus(DELAY);
        if (device == OTHER) {
            /* A zero byte counts down through all 256 values. */
            pause_bus(0);
        }
        if (--space == 0) {
            rx = receive;
            tx = transmit;
            space = WINDOW;
        } else {
            ++rx;
            ++tx;
        }
    } while (--remaining);
    serial_out = 1;
    reader_select = 1;
    other_select = 1;
    clock_pin = 0;
    device = READER;
}

/* Register names assume the reader's serial framing. Addresses on the
 * wire already include the low read/write bit. */
static inline void exchange(byte address, byte data)
{
    tx = transmit;
    *tx = address;
    ++tx;
    *tx = data;
    remaining = 2;
    tx = transmit;
    rx = receive;
    space = WINDOW;
    transfer();
}

static inline void read_fifo(byte index)
{
    exchange(FIFO_DATA | READ, 0);
    tx = &fifo[index];
    rx = receive;
    ++rx;
    *tx = *rx;
}

static inline void pack_reply(void)
{
    tx = reply;
    *tx = FIFO_DATA;
    ++tx;
    rx = fifo;
    *tx = (*rx >> 2) | 0x40;
    ++tx;
    *tx = *rx << 6;
    ++rx;
    *tx = (*rx >> 2) | *tx;
    value = *rx << 6;
    ++tx;
    *tx = value;
}

static inline void write_fifo(byte offset)
{
    /* Overwrite the previous byte with the next address. */
    remaining = 2;
    tx = &reply[offset];
    *tx = FIFO_DATA;
    rx = receive;
    space = WINDOW;
    transfer();
}

void special(void)
{
    exchange(TX_DATA_NUM | READ, 0);
    rx = receive;
    ++rx;
    value = (*rx & 0xf8) | 2;
    exchange(TX_DATA_NUM, value);
    exchange(FRAME_CONTROL, 2);
    exchange(RX_BIT_CONTROL, 0x85);
    exchange(COMMAND, IDLE);

    /* The third FIFO read is performed even though only two bytes
     * contribute to the outgoing bit stream. */
    read_fifo(0);
    read_fifo(1);
    read_fifo(2);
    pack_reply();

    exchange(FIFO_CONTROL | READ, 0);
    rx = receive;
    ++rx;
    value = *rx | FLUSH;
    exchange(FIFO_CONTROL, value);
    write_fifo(0);
    write_fifo(1);
    write_fifo(2);
    exchange(COMMAND, TRANSCEIVE);
}
