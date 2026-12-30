#ifndef GOLDEN_CSR_WRITER_H
#define GOLDEN_CSR_WRITER_H
/* CSR's Windows host headers expect bool from the host. On XAP their
 * typedef must precede C99 bool macros. */
#ifdef _WIN32
#include <stdbool.h>
#endif
#include <gatt.h>
#include <bt_event_types.h>
#include "board.h"

/* Called directly from the application's GATT_ACCESS_IND dispatcher.
 * Pass generated value handles and the trusted game owner at receipt.
 * Return false to continue normal dispatch. No other GATT calls or
 * context switches may occur inside this call, including in exclusive(). */
bool golden_csr_access(const GATT_ACCESS_IND_T *ind, uint16 inventory_handle,
                       uint16 writer_handle, const BoardPeer *owner, uint32_t now);
#endif
