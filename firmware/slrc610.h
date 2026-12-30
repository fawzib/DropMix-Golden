#ifndef GOLDEN_SLRC610_H
#define GOLDEN_SLRC610_H
#include "board.h"

/* The platform has already selected a slot, configured ISO 15693 at 26 kBd,
 * and handed the quiescent FIFO and reader interrupts to the NFC controller.
 * Exactly one bus binding. Each operation must return within a fixed bound.
 * Hold the bus and antenna through cleanup even after revoking permission. */
typedef struct {
    /* One SPI mode 0 transaction, NSS low for two octets, MSB first.
     * Clock <= 10 Mbit/s. NSS high >= 50 ns between transactions.
     * Return the second MISO octet on reads. No pin assignments assumed. */
    bool (*spi)(Octet address, Octet data, Octet *received);
    /* Alternative for a native register API or another verified host bus.
     * Raw register index, no SPI address encoding. */
    bool (*reg)(Octet address, bool write, Octet *value);
    /* Service pending disconnect/update events and sample board time.
     * Provide both actual LoadProtocol selectors from native state, never
     * defaults. Refuse if unknown or if selection or ownership changed.
     * Never reenter the game or a tag transaction from this callback. */
    bool (*ready)(uint32_t *now, unsigned *tx_mode, unsigned *rx_mode);
} SlrcBus;

/* Register once before use. No startup bus access. */
bool slrc610_attach(const SlrcBus *bus);
/* BoardIO.exchange_v callback. Refuses out-of-band requests. */
unsigned slrc610_exchange(const Octet *tx, unsigned length, Octet *rx, unsigned capacity);

/* Optional C3410 protocol window on a register transport. The native
 * scheduler must already hold one antenna, the bus and the IRQ handler.
 * owns() stays true through restoration, even if the app disconnects.
 * configure(0,NULL) applies verified board-specific Type 5 settings.
 * The direct PR03 survey uses configure(0,saved) to check the native
 * transmitter settings that must remain unchanged during NFC-V.
 * configure(7,saved) restores the 18 original settings at 28h..39h.
 * Update the native protocol bookkeeping in configure. End the exclusive
 * window in release. A false result requires hardware isolation, never
 * automatic reuse. All native callbacks must have a fixed time bound. */
typedef struct {
    bool (*owns)(void);
    bool (*configure)(unsigned mode,const Octet *saved);
    void (*release)(bool restored);
} SlrcMode;
bool slrc610_attach_mode(const SlrcMode *mode);
/* Use instead of slrc610_exchange when lending Mode 3 to NFC-V. */
unsigned slrc610_window(const Octet *tx,unsigned length,Octet *rx,unsigned capacity);

/* Alternate binding where the original application owns a synchronous,
 * bounded ISO 15693 driver. It handles the FIFO, CRC, IRQs and cleanup.
 * Check can_send once at the actual transmit boundary, after staging.
 * Never retain this callback, retry or transmit if permission is denied.
 * Report a lost bus or failed cleanup with slrc610_bus_lost(). */
typedef unsigned (*SlrcCommand)(const Octet *tx, unsigned length, Octet *rx,
                                unsigned capacity, bool (*can_send)(void));
bool slrc610_attach_command(bool (*ready)(uint32_t *, unsigned *, unsigned *),
                            SlrcCommand command);
unsigned slrc610_command(const Octet *tx, unsigned length, Octet *rx, unsigned capacity);
/* A failed cleanup disables further custom reader traffic for this boot. */
bool slrc610_faulted(void);
/* A transport unable to guarantee slave selection can latch a bus loss
 * inside its register callback. No further transfers, including cleanup. */
void slrc610_bus_lost(void);
#endif
