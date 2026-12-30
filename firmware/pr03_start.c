/* Application adapter for the PR03 reference link. Native names describe
 * the input/output contract observed in the verified application. No ROM
 * data, installer, storage access or replacement update handler. */
#include <string.h>
#include <timer.h>
#include "pr03_start.h"
#include "csr_boot.h"

extern volatile uint16_t pr03_early_press, pr03_update_pending;
extern bool pr03_pressed(void);
extern void pr03_activity(void);
extern void pr03_idle_lights(void);
extern uint16_t pr03_game_edge(uint16_t *input, uint16_t mode);
extern void pr03_init(uint16_t reason);
extern uint16_t pr03_bus_init(void);
extern void pr03_outputs_init(void);
extern void pr03_power_reader(uint16_t on);
extern void pr03_power_lights(uint16_t on);
extern uint16_t pr03_reader_init(uint16_t *context);
extern uint16_t pr03_status_init(void);
extern void pr03_button_init(void);
extern void pr03_status_mode(uint16_t mode);
extern uint16_t pr03_dispatch(uint16_t *context);
extern void pr03_field(uint16_t on);
extern void pr03_notify(uint16_t *response);
extern bool pr03_event(lm_event_code code, LM_EVENT_T *event);

static BoardPeer peer;
static uint16_t link_handle;
static bool extended, game_scan;

/* A single live game link. The stack assigns the ATT CID and HCI handle
 * independently. Match both notifications to the same typed peer. */
enum { NO_DB, IDLE, ATT_READY, LINK_READY, GRANTED };
static uint16_t phase;
extern volatile uint16_t pr03_game_state, pr03_cid, pr03_game_cid;
extern TYPED_BD_ADDR_T pr03_remote;
/* A missing board permission provider prevents the writer grant. */
#ifndef GOLDEN_SURVEY
extern bool golden_pr03_inventory(Field slots[SLOTS]);
#endif
extern volatile uint16_t pr03_busy, pr03_done;
#ifdef GOLDEN_RESIDENT
/* Serialized application callbacks only. Neither the reservation nor the
 * idle checks establish IRQ exclusion. A board-specific profile must
 * provide that guarantee before enabling the shared hardware. */
enum { AVAILABLE, WRITER_CLAIM, UNAVAILABLE };
static volatile uint16_t port_state;
static uint16_t mapped_slots;

static bool golden_pr03_owns(void) {
    return !pr03_update_pending && port_state==(game_scan ? AVAILABLE : WRITER_CLAIM);
}

static void golden_pr03_release(bool restored) {
    /* Keep a writer claim between frames and through antenna cleanup.
     * Never hand a failed transfer to a different user. */
    if (!restored) port_state=UNAVAILABLE;
}

/* Application events run serially. Check before reserving the writer or
 * consuming its next session number. The shared port is checked again
 * before every submit and acknowledgement. */
uint16_t golden_pr03_contended(void) {
    return game_scan | port_state | pr03_busy | pr03_done | pr03_update_pending;
}

static void golden_pr03_exclusive(bool active) {
    if (port_state!=UNAVAILABLE) port_state=active;
}
#else
extern void golden_pr03_exclusive(bool active);
extern bool golden_pr03_owns(void);
extern void golden_pr03_release(bool);
#endif
const BoardIO golden_pr03_platform = {
    .capabilities=CAP_V4|WRITE_V4,
#ifdef GOLDEN_SURVEY
    .approve_v=golden_pr03_approve_v,
#else
    .inventory=golden_pr03_inventory,
#endif
    .exchange_v=golden_pr03_window,
    .exclusive=golden_pr03_exclusive,
    .light=golden_pr03_light,
    .current=golden_pr03_current
};
extern uint16_t pr03_context[], pr03_slots[];
extern volatile uint16_t pr03_slot_count, pr03_slot_result, pr03_wire;

/* PR03 supplies one nonblocking submission routine for the shared
 * reader and light peripheral. Never enter its synchronous completion wait.
 * Only the application binding uses these independently checked symbols.
 * The board profile must grant the antenna and IRQ lease, supply validated
 * tuning values and restore native ownership on release. */
extern volatile uint16_t pr03_tx[11], pr03_length, pr03_options;
extern const volatile uint16_t pr03_rx;
extern void pr03_io_low(void);
extern void pr03_io_high(void);
extern bool pr03_submit(void);
extern uint16_t pr03_status_send(uint16_t *data,uint16_t size,uint16_t mode);

/* The status lamps and SLRC610 share the peripheral. A zero position
 * submits one register word. Positions 1..5 use PR03's paired, ten-word
 * display. Reserve the bus before touching either payload. */
static bool shared_io(uint16_t *word,unsigned position) {
    if (!golden_pr03_radio.owns() || pr03_busy || pr03_done) return false;
    pr03_io_low();
    pr03_io_high();
    if (!golden_pr03_radio.owns() || pr03_busy || pr03_done) return false;
    if (position) {
        pr03_tx[0]=0x1480;
        for (unsigned i=1;i<=10;++i) pr03_tx[i]=0;
        pr03_tx[position]=*word;
        pr03_tx[position+5]=*word;
        pr03_length=22;
        pr03_options=0x1111;
    } else {
        pr03_tx[0]=*word;
        pr03_length=2;
        pr03_options=0;
    }
    if (pr03_submit()) {
        for (unsigned i=0;i<1024;++i) {
            uint16_t done=pr03_done;
            if (pr03_busy!=1 || done>1) break;
            if (!done) continue;
            if (!golden_pr03_radio.owns()) break;
            if (!position) *word=pr03_rx;
            pr03_done=0;
            pr03_busy=0;
            return true;
        }
    }
    /* Never take ownership of a late reply or release a pending request. */
    return false;
}

bool golden_pr03_register(Octet reg,bool write,Octet *data) {
    uint16_t word=(uint16_t)(reg<<1);
    if (write) word|=(uint16_t)(*data<<8);
    else word|=0xff01u;
    if (!shared_io(&word,0)) {
        golden_pr03_bus_lost();
        return false;
    }
    if (!write) *data=(Octet)(word>>8);
    return true;
}

/* PR03 packs a twelve-bit color into the low nibble and high byte.
 * The candidate RGB order still needs optical verification. No separate
 * button ring channel was identified in this status command. */
void golden_pr03_light(Octet slot,Cue cue,Octet ring_level) {
    static const uint16_t channel[]={0,0x100,1,0x101,0x1000,1};
    if (slot>=5 || (unsigned)cue.color>GOLDEN_RED) return;
    unsigned level=cue.level>>4;
    uint16_t word=channel[cue.color]*level;
    if (cue.color==GOLDEN_AMBER) word|=(level>>1)<<12;
    if (!shared_io(&word,slot+1)) board_reader_fault(golden_csr_now());
}

/* The application supplies one verified antenna profile. The reference
 * link leaves it empty. Restore the exact TxEn bit. Write DrvMode last. PR03's
 * command waits remain outside this path. LoadProtocol has already
 * completed. Check every configured value before allowing any traffic. */
extern const Octet golden_pr03_type5[18];

static bool configure(unsigned mode,const Octet *saved) {
#ifdef GOLDEN_SURVEY
    /* Returning to Mode 3 must depend only on the native snapshot. */
    if (!saved || (mode ? mode!=7 : golden_pr03_type5[0]!=PR03_DRIVE_ON)) return false;
    const Octet *settings=mode ? saved : golden_pr03_type5;
#else
    if (mode!=0 && mode!=7) return false;
    const Octet *settings=mode ? saved : golden_pr03_type5;
    if (!settings || (!mode && !(settings[0] & 8))) return false;
#endif
    for (unsigned i=18;i;) {
        --i;
        Octet expected, value;
#ifdef GOLDEN_SURVEY
        /* Read back TxAmp, TxCon and Txl (29h..2Bh). PR03 selects
         * the carrier and modulation. The factory trims the load. */
        if ((uint16_t)(i-1u)<3u) expected=saved[i];
        else
#endif
        {
            expected=settings[i];
            if (expected>255u || !golden_pr03_register((Octet)(0x28+i),true,&expected)) return false;
        }
        if (!golden_pr03_register((Octet)(0x28+i),false,&value) || value!=expected) return false;
    }
    return true;
}

/* The linker binds golden_pr03_radio to this table. Leave lookup
 * indirect so missing platform entries deny access even with --gc-sections. */
const SlrcMode golden_pr03_default={
    golden_pr03_owns,configure,golden_pr03_release
};

static bool bind_radio(void) {
#ifdef GOLDEN_SURVEY
    /* SLRC610 Rcv (38h). Preserve either physical input mode. Require
     * normal ADC, internal RX and collision detection (levels 0..2). */
    uint16_t rx=golden_pr03_type5[16]&~0x80u;
    if (golden_pr03_type5[0]!=PR03_DRIVE_ON || (uint16_t)(rx-0x10u)>2u) return false;
#else
    if (!(golden_pr03_type5[0]&8)) return false;
#endif
    return golden_pr03_radio.owns && golden_pr03_radio.configure && golden_pr03_radio.release;
}

static bool same_remote(const void *address) {
    return golden_equal((const Octet *)&pr03_remote,(const Octet *)address,
                        sizeof pr03_remote);
}

static void revoke(void) {
    if (phase==GRANTED) board_disconnected(golden_csr_now());
    if (phase!=NO_DB) phase=IDLE;
}

/* Observe results only after PR03 processes each original event. The
 * platform must already be ready. No Golden ATT request can create an owner. */
static void observe_link(lm_event_code code, const LM_EVENT_T *event) {
    if (code==GATT_ADD_DB_CFM) {
        revoke();
        phase=NO_DB;
        if (event->prim_add_db_cfm.result==sys_status_success &&
            bind_radio() &&
            golden_csr_start(&golden_pr03_platform,true,true,golden_csr_now()))
            phase=IDLE;
    } else if (code==GATT_CONNECT_CFM) {
        revoke();
        if (phase==IDLE && event->prim_connect_cfm.result==sys_status_success &&
            event->prim_connect_cfm.cid==pr03_cid) phase=ATT_READY;
    } else if (code==LM_EV_CONNECTION_COMPLETE) {
        if (phase==ATT_READY && !event->connection_complete.data.status &&
            pr03_cid==pr03_game_cid && pr03_game_state==3 &&
            same_remote(&event->connection_complete.data.peer_address_type)) {
            link_handle=event->connection_complete.data.connection_handle;
            phase=LINK_READY;
        } else revoke();
    } else if (code==SM_SIMPLE_PAIRING_COMPLETE_IND) {
        if (event->sm_simple_pairing_complete_ind.status!=sys_status_success ||
            pr03_game_state!=4 || pr03_cid!=pr03_game_cid ||
            !same_remote(&event->sm_simple_pairing_complete_ind.bd_addr)) {
            revoke();
        } else if (phase==LINK_READY) {
            uint32_t now=golden_csr_now();
            phase=IDLE;
            peer.generation=board_writer_bind(pr03_cid,now);
            if (!peer.generation) return;
            if (!board_begin_play(now,true,true)) {
                board_disconnected(now);
                return;
            }
            peer.connection=peer.game_owner=pr03_cid;
            peer.owner_connected=peer.updater_ready=true;
            phase=GRANTED;
        }
    }
}

/* These two callers report the switch to the game. The timer and early
 * power-on sample must always read the original, unfiltered pin. */
uint16_t golden_pr03_game_edge(uint16_t *input, uint16_t mode) {
    if (golden_csr_consumes_button(pr03_pressed())) return 3;
    return pr03_game_edge(input,mode);
}

uint16_t golden_pr03_game_press(void) {
    bool down=pr03_pressed();
    return golden_csr_consumes_button(down) ? 0 : down;
}

static bool same_game(void) {
    return pr03_game_state==4 && pr03_game_cid==peer.game_owner &&
           pr03_cid==peer.game_owner;
}

static bool current_link(void) {
    return phase==GRANTED && !pr03_update_pending && same_game() && board_writer_live(&peer);
}

/* BoardIO.current runs after potentially slow I/O. Check the same game
 * again at that point, even before a disconnect callback can revoke it. */
bool golden_pr03_current(uint32_t *ms) {
    if (!ms) return false;
    *ms=golden_csr_now();
    return current_link();
}

static bool sample(bool *pressed) {
    *pressed=pr03_pressed();
    return current_link();
}

/* Direct synchronous delivery. Never enqueue an event for a later owner.
 * The board invalidates the generation on disconnect and service loss. */
bool golden_pr03_event(lm_event_code code, LM_EVENT_T *event) {
    /* Keep routing the registered handles even after a reader failure.
     * The reader goes offline. The SDK still has the same attribute table. */
    if (!extended) return pr03_event(code,event);
    if (phase==GRANTED && !same_game()) revoke();
    const BoardPeer *owner=phase==GRANTED ? &peer : NULL;
    if (code==LM_EV_DISCONNECT_COMPLETE) {
        if (event->disconnect_complete.data.handle!=link_handle) owner=NULL;
        else if (!event->disconnect_complete.data.status && phase>=LINK_READY)
            phase=IDLE;
    } else if ((code==GATT_DISCONNECT_CFM && event->prim_disconnect_cfm.cid==pr03_cid) ||
               (code==GATT_DISCONNECT_IND && event->prim_disconnect_ind.cid==pr03_cid)) {
        if (phase!=NO_DB) phase=IDLE;
    }
    if (golden_csr_handles_lm(code,event,owner)) {
        /* Golden already answered the request. Preserve PR03's idle
         * timer for activity on the game link without a second reply. */
        if (owner && event->prim_access_ind.cid==pr03_cid) pr03_activity();
        return true;
    }
    bool result=pr03_event(code,event);
    if (result && !pr03_update_pending && event && code==event->event.event_code)
        observe_link(code,event);
    /* PR03 owns the response and sets its flag only after accepting
     * selection. Drop extension ownership before another timer runs.
     * Retry on any subsequent event if a nested operation is returning. */
    if (pr03_update_pending && !board_nfc_stopped())
        golden_csr_quiesce();
    return result;
}

/* The native startup only clears its own working area. The reference
 * linker verifies this count against the complete controller BSS. */
extern uint16_t golden_pr03_bss[GOLDEN_PR03_STATE_WORDS];
extern void pr03_reset(void);

/* Keep the same Firmware Revision String width in both registration
 * modes. The reference link supplies the rest of the verified PR03
 * records. Quiet startup must remain distinguishable from a restore. */
enum { STOCK_WORDS=281, GOLDEN_WORDS=35 };
uint16_t golden_pr03_services[STOCK_WORDS+GOLDEN_WORDS] = {
    [72] = 0x4744, 0x3031,  /* GD01 in place of PR03 */
    [STOCK_WORDS] =
#include "golden_service.inc"
};
uint16_t golden_pr03_timers[11*SIZEOF_APP_TIMER] = {0};

uint16_t *golden_pr03_database(uint16_t *words) {
    if (!extended) {
        *words=STOCK_WORDS;
        if (board_reader_blocked() ||
            !golden_csr_install(GOLDEN_PR03_LAST_HANDLE,59,61,sample))
            return golden_pr03_services;
        extended=true;
    }
    *words=STOCK_WORDS+GOLDEN_WORDS;
    return golden_pr03_services;
}

void golden_pr03_reset(void) {
    memset(golden_pr03_bss,0,sizeof golden_pr03_bss);
    pr03_reset();
}

void golden_pr03_init(uint16_t reason) {
#ifdef GOLDEN_RESIDENT
    /* The uncompressed entry already sampled the switch. Do not take
     * a different decision after spending time decoding the program. */
    if (!golden_csr_reader_allowed(0)) pr03_early_press=0;
#else
    const bool first = pr03_early_press!=0;
    const bool second = pr03_pressed();
    /* Make the decision once, before the application touches the bus.
     * Consume the alternate button request only on a quiet start. */
    if (golden_csr_recovery_boot(reason,first,second) ||
        !golden_csr_reader_allowed(0))
        pr03_early_press=0;
#endif
    pr03_init(reason);
}

/* At these three application sites 0 requests a persistent error record.
 * An intentionally omitted operation is complete. No new reader capability
 * is reported. Both native scan dispatch and Golden access stay inhibited. */
uint16_t golden_pr03_bus_init(void) {
    if (board_reader_blocked()) return 1;
    return pr03_bus_init();
}

uint16_t golden_pr03_reader_init(uint16_t *context) {
    if (board_reader_blocked()) return 1;
    return pr03_reader_init(context);
}

uint16_t golden_pr03_status_init(void) {
    if (board_reader_blocked()) return 1;
    return pr03_status_init();
}

void golden_pr03_outputs_init(void) {
    if (!board_reader_blocked()) pr03_outputs_init();
}

void golden_pr03_button_init(void) {
    if (!board_reader_blocked()) pr03_button_init();
}

/* Keep automatic sleep control in the native power handler. Allow power-off
 * for low voltage and updater shutdown regardless of startup mode. */
void golden_pr03_power_reader(uint16_t on) {
    if (!on || !board_reader_blocked()) pr03_power_reader(on);
}

void golden_pr03_power_lights(uint16_t on) {
    if (!on || !board_reader_blocked()) pr03_power_lights(on);
}

static bool allow_status(void) {
    return !board_reader_blocked() && !board_writer_active();
}

/* GATT output writes and previously queued status callbacks can bypass
 * the mode selector. Cover their common submission before it can touch
 * the shared port or wait for a completion. Leave the native ATT reply
 * with PR03. The writer owns its separate bounded submission. */
uint16_t golden_pr03_status_send(uint16_t *data,uint16_t size,uint16_t mode) {
    if (!allow_status()) return 0;
    return pr03_status_send(data,size,mode);
}

/* The five-second idle callback can reach the light bus directly
 * even with all startup indicator modes disabled. Keep its later
 * disconnect timer under PR03 control in both modes. */
void golden_pr03_idle_lights(void) {
    if (allow_status()) pr03_idle_lights();
}

void golden_pr03_status_mode(uint16_t mode) {
    if (allow_status()) pr03_status_mode(mode);
}

uint16_t golden_pr03_dispatch(uint16_t *context) {
    /* The caller must have cleared the native scan timer first. */
    /* An already queued game request can outlive entry into the writer.
     * Leave Bluetooth events and the update shutdown path running. */
    if (board_writer_active() || game_scan) return 0;
    game_scan=context==pr03_context && context[3]==(uint16_t)pr03_slots &&
              (context[0]==0xa1 || context[0]==0xa3);
#ifdef GOLDEN_RESIDENT
    mapped_slots=0;
    if (game_scan) board_pr03_scan_start(golden_csr_now());
#endif
    uint16_t result=golden_csr_run_reader(context,pr03_dispatch);
    game_scan=false;
    return result;
}

/* A failed hardware cleanup can leave the bus unresponsive. Avoid a
 * second transaction in the native field-off routine. Use its existing
 * reader power-off request, end the walk after clearing the selectors
 * and suppress the partial report. No effect on a healthy scan. */
void golden_pr03_field(uint16_t on) {
    if (!board_reader_blocked()) pr03_field(on);
    else {
        pr03_power_reader(0);
        pr03_wire=4;
    }
}

void golden_pr03_notify(uint16_t *response) {
    if (board_reader_blocked()) return;
#ifdef GOLDEN_RESIDENT
    if (game_scan && current_link())
        /* Android packs the A3 scan mode above the five slot bits. */
        board_pr03_observe(pr03_slots,pr03_context[1]&31u,mapped_slots,golden_csr_now());
#endif
    pr03_notify(response);
}

/* Offline PR03 slot adapter. Only the native zero-result branch reaches
 * this boundary, with count already cleared and the antenna still active.
 * No response is not evidence of a writable field or a particular tag.
 * board_game_open requires a configured radio and a live game link.
 * Reading does not require a writer session or write permission.
 * Only a Golden record uses two zeroes before the eight identity bytes.
 * This branch never edits an existing native record. */
void golden_pr03_empty(Octet *slot, uint16_t *count) {
    pr03_slot_result=0xa003;
    uint16_t wire=pr03_wire;
    if (!game_scan || wire>=5 ||
        count!=pr03_slots+wire || *count || slot!=(Octet *)(pr03_slots+10+350u*wire))
        return;
    GameScan token=board_game_open();
    if (!token) return;
    Octet record[GAME_DETAIL_BYTES];
    record[0]=record[1]=0;
    bool ok=board_game_discover_v(token,record);
    board_game_end(token);
    if (!ok || wire!=pr03_wire || !current_link()) return;
    memcpy(slot,record,sizeof record);
    pr03_slot_result=0;
    pr03_slot_count=1;
#ifdef GOLDEN_RESIDENT
    mapped_slots|=(uint16_t)(1u<<wire);
#endif
}
