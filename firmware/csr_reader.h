#ifndef GOLDEN_CSR_READER_H
#define GOLDEN_CSR_READER_H
#include "slrc610.h"

/* Optional native two-octet register path, with one exclusive owner.
 * submit stages the low octet first and starts exactly one transaction.
 * receive returns true only for a fresh reply to that submission and
 * acknowledges completion once. Both operations must be nonblocking.
 * No address, pin assignments or board-specific starter are supplied.
 * On a bus fault the platform must keep the radio isolated, even while
 * serving the normal Bluetooth updater. Never retry a timed-out command. */
typedef struct {
    bool (*submit)(uint16_t request);
    bool (*receive)(uint16_t *reply);
    bool (*ready)(uint32_t *now,unsigned *tx_mode,unsigned *rx_mode);
} GoldenReaderPort;

bool golden_csr_reader_attach(const GoldenReaderPort *port);

/* Optional PR03 two-octet mailbox. Bind only after the native caller has
 * reserved a single, quiescent bus and completion source. The descriptor
 * and distinct memory locations must remain valid for the entire boot.
 * start must initiate the staged request once, set busy to 1 and return
 * immediately. It must never call the synchronous completion wait.
 * The peripheral owns reply and sets done=1 only after reply is stable.
 * A timeout leaves the pending transaction isolated for the platform.
 * No physical addresses, boot logic or reader reset are provided here. */
typedef struct {
    volatile uint16_t *busy, *done, *request, *length, *options;
    const volatile uint16_t *reply;
    bool (*start)(void);
    bool (*ready)(uint32_t *now,unsigned *tx_mode,unsigned *rx_mode);
} GoldenReaderMailbox;
bool golden_csr_mailbox_attach(const GoldenReaderMailbox *port);
#endif
