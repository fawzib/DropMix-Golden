#ifndef GOLDEN_CSR_RUNTIME_H
#define GOLDEN_CSR_RUNTIME_H
#include "csr_writer.h"

/* C3410 integration for the existing CSR application loop. Use the same
 * clock in the native scan, BoardIO.current and SlrcBus.ready callbacks. */
uint32_t golden_csr_now(void);

/* Last confirmed attribute in the PR03 application from Settings. Checked
 * against the packaged service declarations by probe/test_discovery.py.
 * Use the generated handles for the extension, never infer them at runtime. */
enum { GOLDEN_PR03_LAST_HANDLE=56 };

/* The native button sampler must always supply the current pressed level.
 * Return true only if the bound owner is live and the sample is reliable.
 * Supply the final original DB handle and the two appended value handles.
 * Reserve one extra SDK timer in the application's existing TimerInit. */
typedef bool (*GoldenButton)(bool *pressed);
bool golden_csr_install(uint16 last_native, uint16 report_value, uint16 writer_value,
                        GoldenButton sample);

/* Deliver GATT_ACCESS_IND synchronously with the owner generation at receipt.
 * False passes unrelated events through to the original application. */
bool golden_csr_dispatch(const GATT_ACCESS_IND_T *ind, const BoardPeer *owner);

/* Call before normal AppProcessLmEvent dispatch. If consumed, return
 * TRUE to CSR. Otherwise continue the native handler, including on
 * disconnect. For LM_EV_DISCONNECT_COMPLETE pass the peer snapshot for
 * that HCI link, or NULL for an unrelated link. Never use an HCI handle as
 * a CID. Returning FALSE directly to the SDK stalls its event queue. */
bool golden_csr_handles_lm(lm_event_code code, const LM_EVENT_T *event, const BoardPeer *owner);

/* Ask on a native button sample before dispatching it to the game. */
bool golden_csr_consumes_button(bool down);

/* On OTA request revoke immediately with board_prepare_update(golden_csr_now()).
 * Call this from the outer loop after native callbacks return. Only a true
 * result permits handing control to the original update handler. */
bool golden_csr_quiesce(void);
#endif
