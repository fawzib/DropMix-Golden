#ifndef GOLDEN_CSR_PIO_H
#define GOLDEN_CSR_PIO_H
#include "slrc610.h"

/* Optional mode-0 transport only for a verified dedicated PIO bus. No
 * default pinout. The native driver must already have configured user
 * mode, directions and exclusive control for the entire reader window.
 * Do not use with a running PIO coprocessor on these pins. */
typedef struct { unsigned nss, sck, mosi, miso; } GoldenSpiPins;
bool golden_csr_pio_attach(const GoldenSpiPins *pins,
                           bool (*ready)(uint32_t *, unsigned *, unsigned *));
#endif
