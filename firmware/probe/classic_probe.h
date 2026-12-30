/* Passive diagnostic for a running board with an existing Type A inventory.
 * No radio commands, tag contents, identifiers or board update operations. */
#ifndef GOLDEN_CLASSIC_PROBE_H
#define GOLDEN_CLASSIC_PROBE_H
#include <limits.h>

/* The CSR101x XAP stores even a char in a 16-bit word. Use numeric
 * fields, never a wire-format struct. Time arithmetic must wrap at 32 bits. */
#if ULONG_MAX == 0xffffffffUL
typedef unsigned long ProbeTime;
#elif UINT_MAX == 0xffffffffUL
typedef unsigned int ProbeTime;
#else
#error "The probe requires a 32-bit unsigned clock type"
#endif

enum { PROBE_WINDOW_MS = 10000 };

typedef enum {
    PROBE_IDLE, PROBE_WAITING, PROBE_UNAVAILABLE, PROBE_STOPPED,
    PROBE_NO_SAMPLE, PROBE_EMPTY_OBSERVED, PROBE_AMBIGUOUS, PROBE_READER_ERROR,
    PROBE_OTHER_A, PROBE_CLASSIC_1K_PROFILE
} ProbeResult;

typedef struct {
    ProbeResult result;
    ProbeTime started_ms;
    ProbeTime last_offset_ms;
} ClassicProbe;

typedef enum {
    SAMPLE_UNKNOWN, SAMPLE_EMPTY, SAMPLE_SINGLE_A, SAMPLE_COLLISION, SAMPLE_FAILURE
} ProbeKind;

/* One completed inventory. Supply the time the scan started, with the same
 * monotonic clock as now_ms. Normalize ATQA to the numeric value (0004h).
 * SINGLE_A requires a complete selection and exactly one Type A response.
 * Supply the length only. Never pass a card's serial number. */
typedef struct {
    ProbeKind kind;
    ProbeTime acquired_ms;
    unsigned center_slot;
    unsigned short atqa;
    unsigned short final_sak;
    unsigned short id_bytes;
} ProbeSample;

/* Metadata from a single completed Type A selection, in any slot. */
ProbeResult classic_profile(unsigned short atqa, unsigned short final_sak,
                            unsigned short id_bytes);

/* Zero-initialize once. Call on one event loop, only after normal startup.
 * Set type_a_available only for a proven Type A inventory source.
 * No observation can start or rearm a test. Drop active on cancel, link loss,
 * a change of owner, or when normal play needs the reader. */
void classic_probe_begin(ClassicProbe *p, ProbeTime now_ms, unsigned type_a_available);
ProbeResult classic_probe_tick(ClassicProbe *p, ProbeTime now_ms, unsigned active,
                               const ProbeSample *sample);
#endif
