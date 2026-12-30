#ifndef GOLDEN_BOARD_H
#define GOLDEN_BOARD_H
#include "golden.h"
#include "probe/inventory.h"

#ifdef GOLDEN_SURVEY
#if !defined(GOLDEN_RESIDENT) || !GOLDEN_MAPPED_ONLY
#error "The active survey uses the resident mapped Type 5 profile"
#endif
/* A completed NFC-V listen with no receiver activity. Only the unaddressed
 * inventory and temporary addressed Stay Quiet use this result. */
enum { GOLDEN_V_SILENT=0xffffu };
bool golden_pr03_approve_v(Octet slot,const Octet uid[8],uint16_t capacity);
#endif
#ifdef GOLDEN_RESIDENT
/* Native mailbox state can reject writer entry before a session exists. */
uint16_t golden_pr03_contended(void);
/* Read-only completed game scan. Never use this cache to grant writes. */
void board_pr03_scan_start(uint32_t now);
void board_pr03_observe(const uint16_t slots[10], uint16_t mask, uint16_t mapped, uint32_t now);
#endif

/* Optional Golden service, separate from both the game and firmware updating.
 * The trusted target adapter supplies one instance per physical board. */
enum { CAP_V=1, CAP_TYPE2=2, WRITE_V=4, WRITE_TYPE2=8, CAP_CLASSIC=16, WRITE_CLASSIC=32,
       CAP_TYPE5=64, WRITE_TYPE5=128, CAP_COMPACT_V=256, WRITE_COMPACT_V=512,
       CAP_ILTM=1024, WRITE_ILTM=2048,
       CAP_V4=4096, WRITE_V4=8192,
       SLOTS=5, COMMAND_BYTES=9, STATUS_BYTES=16 };
enum { BEGIN_WRITE=1, KEEP_ALIVE=2, PREVIEW_SEEN=3, EXIT_WRITE=4 };
/* CLASSIC_1K includes NdefFormatable without Ndef. Only a positively
 * identified Classic 1K with an existing NDEF mapping is NDEF_CLASSIC_1K. */
/* NDEF_TYPE5 requires a positively recognized, mapped ISO 15693 tag.
 * Prefer NDEF_TYPE5 on existing mapped media. Pin the chosen profile to the
 * tag for the transaction, including during creation of a SLIX2 container.
 * DEDICATED_V requires independently confirmed four-byte plain user blocks
 * 0..2 on an unmapped replacement. ILTM_USER requires the distinct ILT-M
 * model and an available user bank. MAPPED_V4 is a confirmed Type 5 tag
 * with 4-byte user blocks and addressed single-block I/O. Its capacity
 * includes the CC. Identify storage independently of the game result.
 * Never classify from UID or size alone. */
typedef enum { NO_TAG, ORIGINAL, SLIX2, NDEF_TYPE2, OTHER, CLASSIC_1K, NDEF_CLASSIC_1K,
               NDEF_TYPE5, DEDICATED_V, ILTM_USER, ILT, LEGACY_EPC, MAPPED_V4 } Kind;
typedef struct {
    Kind kind;
    Octet uid[8];     /* V wire order, or zero-padded Type 2 (7), Classic (4), ILT-M serial (6) */
    uint16_t capacity;   /* usable bytes in the selected user area or SDK NDEF mapping */
    /* Fresh permission check covering the whole destination, including all
     * page protections and block locks. Set false if any status is unknown. */
    bool writable;
    Octet uid_length;   /* measured before padding */
} Field;

typedef struct {
    uint16_t capabilities; /* separate opt-in for each proven read and write path */
    bool (*known)(uint16_t printed); /* Optional additional filter on SLRC610. */
#ifdef GOLDEN_SURVEY
    /* The survey obtains identity and geometry from the selected antenna.
     * Reject an unresolved native record and check for another responder.
     * Only the offline profile binds the experimental antenna settings.
     * A quiet field does not prove absence of hidden or identical tags. */
    bool (*approve_v)(Octet slot,const Octet uid[8],uint16_t capacity);
#else
    /* One complete, fresh inventory for all five slots. Fail on collision,
     * multiple tags within any slot, missing coverage, or uncertain reads. */
    bool (*inventory)(Field slots[SLOTS]);
#endif
    /* NFC-V driver supplies the ISO 15693 frame CRC and returns the decoded
     * response length excluding CRC. Zero means an IO error. */
    unsigned (*exchange_v)(const Octet *tx, unsigned length, Octet *rx, unsigned capacity);
    /* Bind to both verified technology and UID. Use only authorized NDEF APIs.
     * No formatting, raw sectors or credential I/O. Report zero length only
     * for a positively identified empty, already formatted NDEF sticker. */
    bool (*read_ndef)(Presence profile, const Octet uid[8], Octet *message, uint16_t cap, uint16_t *length);
    bool (*write_ndef)(Presence profile, const Octet uid[8], const Octet *message, uint16_t length);
    /* Stop normal game input and clear lights on entry, restore on exit.
     * Must never suspend the platform Bluetooth or update service.
     * A release must always relinquish ownership. If board_reader_blocked()
     * is true, leave shared reader and light transactions untouched. */
    void (*exclusive)(bool active);
    void (*light)(Octet slot, Cue cue, Octet ring_level);
    bool (*current)(uint32_t *ms); /* Same monotonic clock as board_tick. See Reader. */
    /* ILT-M only. Bind the selected tag to its verified model and serial.
     * Read six 16-bit user words from offset zero, return count. Write a
     * single user word. No other bank, identity or configuration access. */
    unsigned (*iltm_read)(const Octet serial[8], uint16_t words[6]);
    bool (*iltm_write)(const Octet serial[8], Octet word, uint16_t value);
} BoardIO;

/* Startup registers callbacks only. The normal game and updater run independently.
 * After both services are available, opt in on a fresh owner request only.
 * The update hook stops all custom work until a cold start. It cannot start OTA. */
bool board_init(const BoardIO *platform);
/* The C3410 target enters through golden_csr_start(). Its underlying
 * registration excludes Type A, which is unavailable on SLRC610. */
bool board_init_slrc610(const BoardIO *platform);
bool board_slrc610_ready(void);
/* Only the native startup adapter reports service availability.
 * Loss revokes the old game owner even when the connection stays open. */
void board_slrc610_services(bool ready, uint32_t now);
bool board_catalog_id(uint16_t printed);
enum { GAME_DETAIL_BYTES=10 };
/* For an independently classified replacement in a fresh native scan only.
 * The caller supplies one full NDEF message or compact record and a separate
 * unpublished 10-word entry initialized with the two native prefix octets.
 * No changes on failure. Never pass a rejected original or a live slot. */
bool board_decode_record(const Field *tag, const Octet *value, unsigned length,
                         Octet record[GAME_DETAIL_BYTES]);
/* Called on explicit normal game start, never on boot or just connecting.
 * Authorizes reads only. No Golden control channel required for play. */
bool board_begin_play(uint32_t now, bool owner_connected, bool updater_ready);
/* Explicit owner request in Golden. Enables the separate writer commands. */
bool board_enable_nfc(uint32_t now, bool owner_connected, bool updater_ready);
/* Latch immediately, then let board_tick release game input after all active
 * callbacks have returned. The normal updater owns the handoff. */
void board_prepare_update(uint32_t now);
bool board_nfc_stopped(void);
/* For bounded reader drivers. True only inside the current board-owned
 * addressed frame, before revocation or expiration of a writer session. */
/* Only for a live frame. SLOTS means keep the native game selection. */
unsigned board_frame_slot(void);
bool board_frame_live(const Octet *tx, unsigned length, uint32_t now);
/* Register a single mandatory cleanup from inside the current frame.
 * It runs after the whole per-card lookup or writer tick, including aborts.
 * A failed restore disables the reader and invalidates the result. */
bool board_frame_cleanup(bool (*finish)(void));
/* A shared-reader failure disables all custom paths until cold start.
 * This never disables the native Bluetooth updater. */
void board_reader_fault(uint32_t now);
/* Sticky for this boot. Also covers an update before initialization. */
bool board_reader_blocked(void);

/* One complete native scan, left to right. Use the reader's count and family
 * mask. Leave the optional Type A fields zero unless a single tag was selected.
 * The controller derives the Classic profile itself. No tag memory is read. */
typedef struct {
    InventorySlot tags;
    unsigned short atqa, final_sak, id_bytes;
} BoardSlot;
bool board_observe(const BoardSlot slots[INV_SLOTS], uint32_t started, uint32_t now);
bool board_read_report(unsigned char out[INV_LENGTH], uint32_t now, bool owner_connected);
bool board_command(const Octet *bytes, unsigned length, uint32_t now, bool owner_connected);
/* Serialize all calls on one event loop. Only disconnect and update may run
 * inside an I/O callback. Deliver link loss before returning from that callback,
 * even if the owner reconnected. Never mutate the controller from an ISR. */
void board_disconnected(uint32_t now);
/* True consumes the button for this sample, including a held exit press and
 * its release. All other game inputs can resume when exclusive(false) runs. */
bool board_tick(uint32_t now, bool owner_connected, bool button_down);
/* Includes a pending result until the timer releases control of the slot.
 * Native game button dispatch never drives an extra writer tick. */
bool board_writer_active(void);
bool board_game_button(bool down);
/* Called only when a reserved timer could not be scheduled, outside any
 * in-flight reader access. Surrender the slot without entering OTA. */
void board_timer_failed(uint32_t now);
void board_status(Octet status[STATUS_BYTES]);
/* Separate optional GATT service. Native dispatch must supply the actual
 * requesting connection and live game owner, never values from the packet.
 * Accept ordinary ATT reads and writes with response only. */
#define GOLDEN_SERVICE_UUID "dfa1e1dc-9d5e-4d97-8461-8d0c00c53410"
#define GOLDEN_WRITER_UUID "01a2c08d-2e29-7da6-ad8f-a55ebc367212"
typedef struct {
    uint16_t connection, game_owner;
    bool owner_connected, updater_ready;
    uint32_t generation;
} BoardPeer;
/* Bind once on every new native game owner event, including CID reuse.
 * Stamp queued requests at receipt with this generation. Zero means disabled. */
uint32_t board_writer_bind(uint16_t game_owner, uint32_t now);
bool board_writer_live(const BoardPeer *peer);
/* An LM disconnect can arrive after CID reuse. The owner snapshot must
 * come from event receipt, before the native application changes owners. */
void board_owner_lost(const BoardPeer *peer, uint16_t cid, uint32_t now);
bool board_writer_read(const BoardPeer *peer, unsigned offset, Octet out[STATUS_BYTES]);
bool board_writer_write(const BoardPeer *peer, unsigned offset, bool write_request,
                        const Octet *data, unsigned length, uint32_t now);
/* Only for an independently identified sticker within a normal inventory.
 * Original cards continue to use the original reader, without any fallback. */
uint16_t board_sticker_id(const Field *field);
/* Resolve only the tag selected by the original game. Retain the native
 * slot, UID and ordering. A rejected original has original_id == 0. */
uint16_t board_game_card(const Field *selected, uint16_t original_id);

/* Ordinary game data after native discovery, classification and ordering.
 * Keep transport framing, physical IDs and any identity requests native.
 * One active snapshot per board. Storage belongs to the native scanner.
 * A count is required for each slot, including zero for known empty. */
enum { GAME_SUMMARY_BYTES=3*SLOTS };
typedef struct {
    Octet uid[8], uid_length, slot;
    uint16_t printed;
    bool original;
} GameEntry;
/* Reserve the scan before native discovery starts. A nonzero token names
 * one active scan. Keep the entry array live and unmodified until end.
 * Output buffers must be separate from the entry array. */
typedef uint32_t GameScan;
GameScan board_game_open(void);
void board_game_end(GameScan scan);
/* Preferred when the native scanner owns the full ordered list. Open
 * before inventory, resolve only independently classified replacements,
 * and close after use. The caller keeps its native checks on duplicate
 * identities, complete discovery, order, freshness and the owner. Do not
 * publish a partial scan. Never call this for an original. Output must be
 * separate from the field and is left untouched on failure. */
bool board_game_resolve(GameScan scan, const Field *field, Octet out[8]);
/* Optional, read-only discovery in an exclusive ISO 15693 window on one
 * native-selected antenna. Only use for a potential replacement, never
 * as a fallback for a rejected original. One inventory slot cannot establish
 * the physical order or prove there is only one tag. Keep the native scan
 * checks. Pass an unpublished ten-word record with two known prefix words.
 * Failure invalidates the optional scan and leaves the output untouched. */
bool board_game_discover_v(GameScan scan, Octet record[GAME_DETAIL_BYTES]);
#ifndef GOLDEN_SURVEY
/* Alternative for platforms needing complete reports from the controller. */
bool board_game_expect(GameScan scan, GameEntry *entries, unsigned capacity,
                       const Octet expected[SLOTS]);
/* Call with the selected antenna active, once per entry, in native order.
 * Supply an already validated ID for originals. A rejected original or
 * incomplete read invalidates the entire optional snapshot. */
bool board_game_add(GameScan scan, Octet slot, const Field *field, uint16_t original_id);
/* A3 summary body only, or one requested CTI-only stack. The host retains
 * ownership of the transport envelope, request mode and fragmentation. */
bool board_game_summary(GameScan scan, Octet *out, unsigned capacity);
bool board_game_stack(GameScan scan, Octet slot, Octet *out,
                      unsigned capacity, unsigned *length);
/* A native game-ID request uses the same order. Match each record to the
 * physical UID. The two leading bytes remain platform data. Supply an
 * already accepted original's game ID verbatim, zeros for a replacement.
 * Never pass these application records to a tag writer or a credential API. */
typedef struct {
    Octet uid[8], uid_length;
    Octet prefix[2], original_id[8];
} GameIdentity;
bool board_game_details(GameScan scan, Octet slot, const GameIdentity *native,
                        unsigned count, Octet *out, unsigned capacity, unsigned *length);
#endif
#endif
