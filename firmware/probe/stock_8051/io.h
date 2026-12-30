/* PR03 serial controller. The allocation comments are part of the target ABI.
 * DATA and IDATA address internal RAM. SFRs and bits are separate I/O spaces.
 * Register variables are shared across calls. A and the shift register
 * overlap, but never have a live value at the same time. */
typedef unsigned char byte;

enum {
    WINDOW = 24, MODE_INDEX = 23, SPECIAL = 0xaa, OTHER_BUS = 0x11,
    READER = 1, OTHER = 2, DELAY = 72,
    READ = 1, COMMAND = 0x00, FIFO_CONTROL = 0x04, FIFO_DATA = 0x0a,
    RX_BIT_CONTROL = 0x18, TX_DATA_NUM = 0x5c, FRAME_CONTROL = 0x66,
    IDLE = 0, TRANSCEIVE = 7, FLUSH = 0x10
};

extern volatile byte port0;          /* sfr 0x80 */
extern volatile byte port1;          /* sfr 0x90 */
extern volatile byte port2;          /* sfr 0xa0 */
extern volatile byte port3;          /* sfr 0xb0 */
extern volatile byte host_signal;    /* sfr 0x9e */
extern volatile byte interrupt_mask; /* sfr 0xa8 */
extern volatile byte setup;          /* sfr 0xc0 */
extern volatile byte control;        /* sfr 0xd8 */
extern volatile _Bool clock_pin;     /* bit 0x85 */
extern volatile _Bool serial_out;    /* bit 0x87 */
extern volatile _Bool edge_trigger;  /* bit 0x88 */
extern volatile _Bool pending;       /* bit 0x89 */
extern volatile _Bool serial_in;     /* bit 0x90 */
extern volatile _Bool other_select;  /* bit 0xa0 */
extern volatile _Bool reader_select; /* bit 0xa3 */

extern volatile byte length;         /* data 0x40 */
extern volatile byte length_high;    /* data 0x41 */
extern volatile byte complete;       /* data 0x46 */
extern volatile byte complete_high;  /* data 0x47 */
extern volatile byte receive[24];    /* idata 0x50 */
extern volatile byte transmit[24];   /* idata 0x68 */
/* Scratch space inside the two windows during a special request. */
extern volatile byte fifo[3];        /* idata 0x58 */
extern volatile byte reply[4];       /* idata 0x70 */

extern volatile byte *rx;            /* reg 0 */
extern volatile byte *tx;            /* reg 1 */
extern volatile byte *saved_rx;      /* reg 2 */
extern byte space;                   /* reg 3 */
extern byte device;                  /* reg 4 */
extern volatile byte delay;          /* reg 5 */
extern byte remaining;               /* reg 6 */
extern byte bits;                    /* reg 7 */
extern byte value;                   /* accumulator */
extern unsigned short shift;         /* shifter */

void wait_cycles(byte cycles);
void reset_vector(void);             /* vector 0 3 */
void external_interrupt(void);       /* vector 3 2 */
void initialize(void);
void handle_request(void);           /* interrupt */
void transfer(void);
void special(void);
