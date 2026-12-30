/* Portable, unflashed Golden sticker controller. No dependencies on stock firmware. */
#ifndef GOLDEN_H
#define GOLDEN_H
#include <stdint.h>
#include <stdbool.h>

/* The CSR101x stores one protocol octet per addressable character. */
typedef unsigned char Octet;

#define USER_BYTES 316
#define COMPACT_BYTES 12
#define MAPPED_BYTES 52 /* 4-byte CC + 2-byte TLV header + 45-byte message + terminator */
/* Optional build for mapped Type 5 only. Use the same option in every
 * translation unit. Physical capacity and controller storage are distinct. */
#ifndef GOLDEN_MAPPED_ONLY
#define GOLDEN_MAPPED_ONLY 0
#endif
#if GOLDEN_MAPPED_ONLY && !defined(GOLDEN_SLRC610_ONLY)
#error The mapped build requires the SLRC610 target.
#endif
#define IMAGE_BYTES (GOLDEN_MAPPED_ONLY ? MAPPED_BYTES : USER_BYTES)
typedef Octet Image[IMAGE_BYTES];
typedef enum { PLAY, PLACE, REVIEW, READY, WRITE, VERIFY, RESULT, COPY_FAILED } Phase;
typedef enum { NONE, CANCELED, REJECTED, UNVERIFIED, VERIFIED } Result;
typedef enum { EMPTY, ONE_SLIX2, ONE_TYPE2, UNSAFE, ONE_CLASSIC,
               ONE_TYPE5, ONE_COMPACT_V, ONE_ILTM, ONE_MAPPED_V4 } Presence;
typedef enum { GOLDEN_OFF, GOLDEN_BLUE, GOLDEN_AMBER, GOLDEN_VIOLET, GOLDEN_GREEN, GOLDEN_RED } Color;
typedef struct { Color color; Octet level; } Cue;

/* The adapter must perform bounded, UID-addressed I/O. Report a supported tag only
 * for one isolated writable test tag in the chosen slot, with all others clear.
 * Native recognition alone says nothing about writable storage. Require
 * independent clearance of the same physical target. Type 2 and Classic
 * use distinct SDK profiles for NDEF. Neither uses the Type 5 block path. */
typedef struct {
    Presence (*scan)(Octet slot, Octet uid[8]);
    bool (*read)(const Octet uid[8], Image bytes);
    bool (*write4)(const Octet uid[8], Octet block, const Octet data[4]);
    bool (*read_ndef)(Presence profile, const Octet uid[8], Octet *message, uint16_t capacity, uint16_t *count);
    bool (*write_ndef)(Presence profile, const Octet uid[8], const Octet *message, uint16_t count);
    /* Nonblocking. Always sample current monotonic ms and return whether the
     * original owner is still connected. This is required for every write. */
    bool (*current)(uint32_t *ms);
    /* Dedicated user data only. Unit size is 4 bytes on V, 2 on ILT-M. */
    bool (*read_compact)(Presence, const Octet uid[8], Octet bytes[COMPACT_BYTES]);
    bool (*write_compact)(Presence, const Octet uid[8], Octet unit, const Octet *bytes);
} Reader;

typedef struct {
    Phase phase;
    Result result;
    Presence profile;
    uint32_t session, began, contact, pressed, ended;
    uint16_t card, previous;
    Octet slot, uid[8], block;
    bool blank, down, released, fresh, touched;
    /* Share full-size readback storage with the mutually exclusive play
     * path. A raw SLIX2 target has only zeroes after the first 52 octets. */
    Image before, work;
    Octet target[MAPPED_BYTES];
} Golden;

/* The application supplies a fresh session number and a valid printed CTI.
 * Use the saved UID separately for physical identity. Validate the tag profile
 * first, then check the returned ID in the game catalog. */
/* Element count, including the full word of each Octet on XAP. */
bool golden_equal(const Octet *a, const Octet *b, unsigned count);
uint16_t golden_read(const Image data);
uint16_t golden_read_ndef(const Octet *message, uint16_t count);
uint16_t golden_mapped_id(const Octet image[MAPPED_BYTES]);
uint16_t golden_read_compact(const Octet bytes[COMPACT_BYTES]);
bool golden_slix2(const Octet uid[8]);
bool golden_begin(Golden *g, uint32_t session, uint16_t card, Octet slot, uint32_t now);
void golden_contact(Golden *g, uint32_t session, uint32_t now, bool preview_shown);
void golden_cancel(Golden *g, uint32_t now);
bool golden_expired(const Golden *g, uint32_t now);
void golden_tick(Golden *g, const Reader *reader, uint32_t now, bool connected, bool button);
Cue golden_light(const Golden *g, uint32_t now);
#endif
