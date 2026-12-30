#ifndef GOLDEN_CSR_BOOT_H
#define GOLDEN_CSR_BOOT_H
#include "board.h"

/* First decision in AppInit, before diagnostics and peripheral setup.
 * Use the actual power-on sample and an independent current sample.
 * A true result requests the normal Bluetooth service path for this boot,
 * without reader, status output or button events. Never select an image,
 * change pairing state, or start an upload here. */
bool golden_csr_recovery_boot(uint16_t last_sleep, bool held_at_reset, bool held_now);

/* Sample diagnostics before the first native reader initialization. Check
 * again on connection and before entering a scheduled native scan. False
 * means return through the reader's failure path without submitting I/O.
 * Keep Bluetooth and the original updater running regardless of the result.
 * True only permits the original reader. Golden still needs both services. */
bool golden_csr_reader_allowed(uint32_t now);

/* Pass the existing reader context and either the original initializer or
 * the scan dispatcher after the native callback has retired its timer.
 * A return of zero means initialization failed or no work was dispatched.
 * Call only on the serialized application loop after sampling diagnostics.
 * No target addresses are bound here. */
typedef uint16_t (*GoldenNativeReader)(uint16_t *context);
uint16_t golden_csr_run_reader(uint16_t *context, GoldenNativeReader task);

/* Call on the application event loop before native diagnostics are cleared,
 * initially with both readiness flags false. Call again on every change
 * of native service availability. Loss revokes pending sessions.
 * True registers the platform once. It never starts a scan or a write. */
bool golden_csr_start(const BoardIO *platform, bool game_ready,
                      bool updater_ready, uint32_t now);
#endif
