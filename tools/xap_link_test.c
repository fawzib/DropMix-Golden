/* Offline link fixture only. No board initialization, pairing, GATT
 * database, reader, live update service or flash image. The native C3410
 * application must provide its own four callbacks in an actual build. */
#ifndef GOLDEN_LINK_TEST
#error Link test only
#endif
#include <main.h>
#include <ls_app_if.h>
/* In the CSR headers bool is unsigned. Keep that native return type
 * even after the controller includes the C99 stdbool.h macros. */
typedef bool CsrResult;
#ifdef GOLDEN_LINK_EXTENSION
#include "firmware/csr_boot.h"
#include "firmware/csr_runtime.h"
#endif

static volatile uint16 native_events;
static volatile sleep_state last_state;

void AppPowerOnReset(void) {
    native_events=0;
}

void AppInit(sleep_state last_sleep_state) {
    last_state=last_sleep_state;
#ifdef GOLDEN_LINK_EXTENSION
    /* No hardware or native services are bound in the test. */
    golden_csr_start(0,false,false,golden_csr_now());
#endif
}

void AppProcessSystemEvent(sys_event_id id, void *data) {
    ++native_events;
}

CsrResult AppProcessLmEvent(lm_event_code code, LM_EVENT_T *event) {
#ifdef GOLDEN_LINK_EXTENSION
    if (golden_csr_handles_lm(code,event,0)) return TRUE;
#endif
    /* This counter stands in for native event dispatch, which is
     * absent from the fixture. CSR FALSE would stall the queue. */
    ++native_events;
    return TRUE;
}
