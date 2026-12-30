/* Host-only startup diagnostics. Use the SDK headers on the target. */
#ifndef GOLDEN_TEST_PANIC_H
#define GOLDEN_TEST_PANIC_H
#include <gatt.h>
#define PANIC_NONE 0
sys_status PanicReadAppPanic(uint16 *app);
sys_status PanicReadFwFault(uint16 *fault);
#endif
