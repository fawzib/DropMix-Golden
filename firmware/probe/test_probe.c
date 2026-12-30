/* Host tests only. No board SDK, reader or firmware update required. */
#include "classic_probe.h"
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

static const ProbeSample observed = {
    .kind = SAMPLE_SINGLE_A, .center_slot = true, .acquired_ms = 51,
    .atqa = 0x0004, .final_sak = 0x08, .id_bytes = 4
};

static void check(ProbeSample sample, ProbeResult expected) {
    ClassicProbe p = {0};
    classic_probe_begin(&p, 50, true);
    assert(classic_probe_tick(&p, 52, true, &sample) == expected);
    /* Late success cannot replace an error or restart a test. */
    assert(classic_probe_tick(&p, 53, true, &observed) == expected);
    assert(classic_probe_tick(&p, 54, false, NULL) == expected);
}

int main(void) {
    ClassicProbe p = {0};
    assert(classic_probe_tick(&p, 0, true, &observed) == PROBE_IDLE);
    classic_probe_begin(&p, 50, false);
    assert(classic_probe_tick(&p, 52, true, &observed) == PROBE_UNAVAILABLE);
    classic_probe_begin(&p, 50, true);
    ProbeSample s = observed;
    s.center_slot = false;
    assert(classic_probe_tick(&p, 52, true, &s) == PROBE_WAITING);
    s = observed;
    s.acquired_ms = 49;
    assert(classic_probe_tick(&p, 53, true, &s) == PROBE_WAITING);
    s.acquired_ms = 50;
    assert(classic_probe_tick(&p, 53, true, &s) == PROBE_WAITING);
    s.acquired_ms = 56;
    assert(classic_probe_tick(&p, 55, true, &s) == PROBE_WAITING);
    classic_probe_begin(&p, 9999, true);
    assert(classic_probe_tick(&p, 10050, true, &observed) == PROBE_NO_SAMPLE);
    classic_probe_begin(&p, 50, true);
    s.kind = SAMPLE_EMPTY;
    assert(classic_probe_tick(&p, 56, true, &s) == PROBE_WAITING);
    /* One empty sample cannot establish continuous coverage. A late older
     * match and a duplicate timestamp must not supersede it. */
    assert(classic_probe_tick(&p, 57, true, &observed) == PROBE_WAITING);
    s.kind = SAMPLE_SINGLE_A;
    assert(classic_probe_tick(&p, 58, true, &s) == PROBE_WAITING);
    assert(classic_probe_tick(&p, 10050, true, NULL) == PROBE_EMPTY_OBSERVED);
    classic_probe_begin(&p, 50, true);
    s.kind = SAMPLE_EMPTY;
    assert(classic_probe_tick(&p, 56, true, &s) == PROBE_WAITING);
    s = observed;
    s.acquired_ms = 57;
    assert(classic_probe_tick(&p, 58, true, &s) == PROBE_CLASSIC_1K_PROFILE);
    classic_probe_begin(&p, 50, true);
    assert(classic_probe_tick(&p, 52, false, &observed) == PROBE_STOPPED);
    assert(classic_probe_tick(&p, 53, true, &observed) == PROBE_STOPPED);
    classic_probe_begin(&p, UINT32_MAX-100, true);
    assert(classic_probe_tick(&p, 52, true, &observed) == PROBE_CLASSIC_1K_PROFILE);
    classic_probe_begin(&p, UINT32_MAX-100, true);
    assert(classic_probe_tick(&p, 9899, true, &observed) == PROBE_NO_SAMPLE);

    check(observed, PROBE_CLASSIC_1K_PROFILE);
    s = observed;
    s.kind = SAMPLE_UNKNOWN; check(s, PROBE_READER_ERROR);
    s.kind = SAMPLE_COLLISION; check(s, PROBE_AMBIGUOUS);
    s.kind = SAMPLE_FAILURE; check(s, PROBE_READER_ERROR);
    s = observed;
    s.id_bytes = 0; check(s, PROBE_READER_ERROR);
    s.id_bytes = 7; check(s, PROBE_OTHER_A);
    s.id_bytes = 10; check(s, PROBE_OTHER_A);
    s.id_bytes = 0x0104; check(s, PROBE_READER_ERROR);
    s = observed;
    s.final_sak = 0x0108; check(s, PROBE_READER_ERROR);
    s.final_sak = 0xffff; check(s, PROBE_READER_ERROR);
    s = observed;
    for (unsigned long i=0; i<65536UL; ++i) {
        s.atqa = (uint16_t)i;
        check(s, i == 4 ? PROBE_CLASSIC_1K_PROFILE : PROBE_OTHER_A);
    }
    s = observed;
    for (unsigned i=0; i<256u; ++i) {
        s.final_sak = (unsigned short)i;
        check(s, i == 8 ? PROBE_CLASSIC_1K_PROFILE :
                 (i & 4u) ? PROBE_AMBIGUOUS : PROBE_OTHER_A);
    }
    puts("PASS Classic 1K profile, 65536 ATQA and 256 SAK values varied independently.");
    puts("PASS unavailable reader, wrong slot, missing/empty samples, collision, errors, stale input, timeout, cancellation, clock wrap.");
    return 0;
}
