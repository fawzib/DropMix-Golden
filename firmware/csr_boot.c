/* Optional CSR101x application hook. No reset, OTA, panic-clear or storage
 * writes. Keep the native application in charge of service initialization. */
#ifdef _WIN32
#include <stdbool.h>
#endif
#include <panic.h>
#include <sleep.h>
#include "csr_boot.h"

static bool sampled, recovery;

bool golden_csr_recovery_boot(uint16_t last_sleep, bool held_at_reset, bool held_now) {
    /* An ordinary button wake must not opt the owner into recovery. */
    if (!sampled && held_at_reset && held_now &&
        (last_sleep==sleep_state_cold_powerup || last_sleep==sleep_state_warm_powerup ||
         last_sleep==sleep_state_warm_reset)) {
        sampled=true;
        recovery=true;
        board_reader_fault(0);
    }
    return recovery;
}

bool golden_csr_reader_allowed(uint32_t now) {
    if (!sampled) {
        /* A05 fault.xml reserves firmware fault ID 0 for NONE. Success
         * without an output is unsafe too. Never resample a cleared record. */
        uint16 app=0xffffu, fault=0xffffu;
        sys_status a=PanicReadAppPanic(&app);
        sys_status f=PanicReadFwFault(&fault);
        sampled=true;
        if (a!=sys_status_success || f!=sys_status_success ||
            app!=PANIC_NONE || fault!=0) board_reader_fault(now);
    }
    return !board_reader_blocked();
}

uint16_t golden_csr_run_reader(uint16_t *context, GoldenNativeReader task) {
    if (!sampled || !task || !context || board_reader_blocked()) return 0;
    return task(context);
}

bool golden_csr_start(const BoardIO *platform, bool game_ready,
                      bool updater_ready, uint32_t now) {
    static bool registered;
    if (!golden_csr_reader_allowed(now)) return false;
    bool ready=game_ready && updater_ready;
    if (registered) board_slrc610_services(ready,now);
    else if (ready) registered=board_init_slrc610(platform);
    return registered && board_slrc610_ready();
}
