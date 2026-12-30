#ifdef _WIN32
#include <stdbool.h>
#endif
#include <timer.h>
#include "csr_runtime.h"

static uint16 report_handle, writer_handle;
static GoldenButton sample_button;
static timer_id timer=TIMER_INVALID;
static bool in_tick, in_access;

uint32_t golden_csr_now(void) {
#if defined(CSR101x) && defined(GOLDEN_RESIDENT)
    /* Divide the three 16-bit microsecond words by 1000, most significant
     * first. XAP udiv leaves the remainder in AH and quotient in AL.
     * Only the last two quotient words are needed for modulo-2^32 ms. */
    uint16 high=0, scale=1000;
    uint32_t ticks=TimeGet48(&high), result;
    uint16 mid=(uint16)(ticks>>16), low=(uint16)ticks;
    __asm__("ld ah,#0\n\tld al,%f2\n\tudiv %f3\n\t"
            "ld al,%f1\n\tudiv %f3\n\tst al,%f1\n\t"
            "ld al,%f4\n\tudiv %f3\n\tld ah,%f1"
            : "=d"(result), "+m"(mid)
            : "m"(high), "m"(scale), "m"(low));
    return result;
#else
    /* XAP has a 32-bit long. Split 2^32 microseconds into 4294967 ms
     * and 296 us. Preserve the carry and the controller's modulo-2^32 ms. */
    uint16 high=0;
    uint32_t low=TimeGet48(&high);
    uint32_t rem=(uint32_t)high*296u + low%1000u;
    return (uint32_t)high*UINT32_C(4294967) + low/1000u + rem/1000u;
#endif
}

bool golden_csr_install(uint16 last_native, uint16 report_value, uint16 writer_value,
                        GoldenButton sample) {
    /* Reserve all of PR03 even if the caller supplies a stale endpoint.
     * The appended service and each declaration occupy their own handle.
     * Compare before subtracting to keep this safe on 16-bit targets. */
    if (sample_button || !sample || last_native<GOLDEN_PR03_LAST_HANDLE ||
        report_value<=last_native || report_value-last_native<3 ||
        writer_value<=report_value || writer_value-report_value<2) return false;
    report_handle=report_value;
    writer_handle=writer_value;
    sample_button=sample;
    return true;
}

bool golden_csr_quiesce(void) {
    uint32_t now=golden_csr_now();
    board_prepare_update(now);
    if (in_tick || in_access) return false;
    in_tick=true;
    if (timer!=TIMER_INVALID) {
        timer_id old=timer;
        timer=TIMER_INVALID;
        TimerDelete(old);
    }
    /* This tick can only release ownership. It cannot issue a radio frame. */
    board_tick(now,false,false);
    in_tick=false;
    return board_nfc_stopped();
}

static void expired(timer_id id);

static void schedule(void) {
    if (timer!=TIMER_INVALID || !board_writer_active()) return;
    timer=TimerCreate(20u*MILLISECOND,true,expired);
    if (timer==TIMER_INVALID) {
        /* No timing guarantee. Revoke and surrender the reader for this
         * boot. Never reset the device or call the OTA implementation. */
        in_tick=true;
        board_timer_failed(golden_csr_now());
        in_tick=false;
    }
}

static void expired(timer_id id) {
    if (id==TIMER_INVALID || id!=timer) return;
    timer=TIMER_INVALID; /* CSR frees a one-shot timer before the callback. */
    /* A nested expiry must leave the outer call free to rearm. */
    if (in_tick || in_access || !board_writer_active()) return;
    in_tick=true;
    bool down=true;
    bool live=sample_button(&down);
    board_tick(golden_csr_now(),live,down);
    in_tick=false;
    schedule();
}

bool golden_csr_dispatch(const GATT_ACCESS_IND_T *ind, const BoardPeer *owner) {
    if (!sample_button || !ind || (ind->handle!=report_handle && ind->handle!=writer_handle))
        return false;
    in_access=true;
    bool handled=golden_csr_access(ind,report_handle,writer_handle,owner,golden_csr_now());
    in_access=false;
    /* Timer work only after the access handler has returned its ATT reply. */
    if (handled) schedule();
    return handled;
}

bool golden_csr_handles_lm(lm_event_code code, const LM_EVENT_T *event, const BoardPeer *owner) {
    if (!event || code!=event->event.event_code) return false;
    if (code==GATT_ACCESS_IND) return golden_csr_dispatch(&event->prim_access_ind,owner);
    /* Never claim disconnects. Revoke before the native handler frees
     * connection state. Both the local and remote close paths matter. */
    if (code==GATT_DISCONNECT_IND || code==GATT_DISCONNECT_CFM) {
        uint16 cid=code==GATT_DISCONNECT_IND ? event->prim_disconnect_ind.cid
                                            : event->prim_disconnect_cfm.cid;
        board_owner_lost(owner,cid,golden_csr_now());
    } else if (code==LM_EV_DISCONNECT_COMPLETE && owner &&
               !event->disconnect_complete.data.status) {
        /* PR03 handles the link completion even without a preceding GATT
         * close. The HCI handle is not an ATT CID. Use the matched peer
         * from receipt, including its generation, before native teardown. */
        board_owner_lost(owner,owner->connection,golden_csr_now());
    }
    return false;
}

bool golden_csr_consumes_button(bool down) {
    return board_game_button(down);
}
