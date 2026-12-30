/* Uncompressed entry points for the offline A05 application link.
 * There are no loader or storage operations. A fresh load supplies the
 * initial tables. Never call into the controller on a quiet startup. */
#include <sleep.h>
#include <sys_events.h>
#include <string.h>
#include "firmware/pr03_start.h"

extern bool golden_unpack(uint16_t *, uint16_t, uint16_t, const uint16_t *, uint16_t *);
extern uint16_t golden_text[], golden_state[], golden_counters[], golden_services[];
extern volatile uint16_t pr03_early_press;
extern void pr03_reset(void);
extern void pr03_system(sys_event_id id, void *data);
extern volatile uint16_t pr03_event_pending;
extern bool pr03_pressed(void);
extern void pr03_init(uint16_t reason);
extern bool pr03_event(lm_event_code code, LM_EVENT_T *event);
extern void pr03_power_reader(uint16_t on);
extern void pr03_power_lights(uint16_t on);

void golden_reset(void);
void golden_system(sys_event_id id, void *data);
void golden_enter(uint16_t reason);
bool golden_event(lm_event_code code, LM_EVENT_T *event);
uint16_t *golden_table(uint16_t *count);

/* The last 13 entries are addresses for native XAP call sites only.
 * Their arguments are passed unchanged. The quiet leaves either ignore
 * them and return a constant in AL, or accept a power request. */
typedef void (*Address)(void);
typedef struct {
    void (*init)(uint16_t);
    bool (*event)(lm_event_code, LM_EVENT_T *);
    uint16_t *(*database)(uint16_t *);
    Address sites[13];
} Routes;
typedef char route_width[sizeof(Routes)==16 ? 1 : -1];

static uint16_t *quiet_table(uint16_t *count) {
    *count=281;
    return golden_services;
}

static uint16_t skip(void) { return 0; }
static uint16_t ready(void) { return 1; }
static void reader_off(uint16_t on) { if (!on) pr03_power_reader(0); }
static void lights_off(uint16_t on) { if (!on) pr03_power_lights(0); }

/* Writable on fresh load. A null init marks the first AppInit only. */
Routes golden_active={
    NULL, pr03_event, quiet_table,
    { (Address)ready, (Address)ready, (Address)ready, (Address)skip,
      (Address)skip, (Address)skip, (Address)skip, (Address)skip,
      (Address)skip, (Address)skip, (Address)skip, (Address)reader_off, (Address)lights_off }
};

/* Persistent fallback outside the decoder and controller working area. */
const Routes golden_quiet={
    pr03_init, pr03_event, quiet_table,
    { (Address)ready, (Address)ready, (Address)ready, (Address)skip,
      (Address)skip, (Address)skip, (Address)skip, (Address)skip,
      (Address)skip, (Address)skip, (Address)skip, (Address)reader_off, (Address)lights_off }
};

const Routes golden_normal={
    golden_pr03_init, golden_pr03_event, golden_pr03_database,
    { (Address)golden_pr03_bus_init, (Address)golden_pr03_reader_init,
      (Address)golden_pr03_status_init, golden_pr03_outputs_init, golden_pr03_button_init,
      (Address)golden_pr03_status_mode, golden_pr03_idle_lights,
      (Address)golden_pr03_status_send, (Address)golden_pr03_dispatch,
      (Address)golden_pr03_game_edge, (Address)golden_pr03_game_press,
      (Address)golden_pr03_power_reader, (Address)golden_pr03_power_lights }
};

/* Only a power callback can discard a prior decision. A non-null
 * destination here means that a previous initializer already consumed
 * the packed program. Stay quiet even if the switch has been released.
 * An HCI-only reinitialization does not run this callback. */
enum { RETAINED_START=2 }; /* Private until AppInit. Native samples are 0 or 1. */
void golden_reset(void) {
    pr03_reset();
    if (golden_active.init) {
        /* Never return from a retained reset with the old event targets. */
        memcpy(&golden_active,&golden_quiet,sizeof golden_active);
        pr03_early_press=RETAINED_START;
    }
}

/* The native power callback has already sampled the button. A repeated
 * AppInit must not enter a decoder that has since been cleared. */
void golden_enter(uint16_t reason) {
    uint16_t press=pr03_early_press;
    if (!golden_active.init || press==RETAINED_START) {
        golden_active.init=pr03_init;
        bool quiet=press==RETAINED_START || (press && pr03_pressed() &&
            (reason==sleep_state_cold_powerup || reason==sleep_state_warm_powerup ||
             reason==sleep_state_warm_reset));
        if (!quiet) {
            quiet=!golden_unpack(golden_text,GOLDEN_TEXT_WORDS,GOLDEN_PACKED_WORDS,
                                 golden_state,golden_counters);
            memset(golden_counters,0,1664);
        }
        if (quiet) pr03_early_press=0;
        else memcpy(&golden_active,&golden_normal,sizeof golden_active);
        memset(golden_state,0,GOLDEN_STATE_WORDS);
    }
    golden_active.init(reason);
}

/* A PIO change can already be pending when quiet startup omits the
 * button mask. Preserve PR03's common acknowledgement, without entering
 * its state-dependent debounce or queuing a zero as a game event.
 * Forward all other events, including the peripheral completion. */
void golden_system(sys_event_id id, void *data) {
    if (id==sys_event_pio_changed && golden_active.event==pr03_event)
        pr03_event_pending=0;
    else pr03_system(id,data);
}

bool golden_event(lm_event_code code, LM_EVENT_T *event) {
    return golden_active.event(code,event);
}

uint16_t *golden_table(uint16_t *count) {
    return golden_active.database(count);
}
