#include "classic_probe.h"

ProbeResult classic_profile(unsigned short atqa, unsigned short final_sak,
                            unsigned short id_bytes) {
    /* NXP MF1S50yyX/V1 tables 11 and 12. No memory or identity inference. */
    if (final_sak > 0xffu || (id_bytes != 4 && id_bytes != 7 && id_bytes != 10))
        return PROBE_READER_ERROR;
    if (final_sak & 0x04u) return PROBE_AMBIGUOUS;
    if (atqa == 0x0004u && final_sak == 0x08u && id_bytes == 4)
        return PROBE_CLASSIC_1K_PROFILE;
    return PROBE_OTHER_A;
}

void classic_probe_begin(ClassicProbe *p, ProbeTime now_ms, unsigned type_a_available) {
    if (!p || p->result == PROBE_WAITING) return;
    p->started_ms = now_ms;
    p->last_offset_ms = 0;
    p->result = type_a_available ? PROBE_WAITING : PROBE_UNAVAILABLE;
}

ProbeResult classic_probe_tick(ClassicProbe *p, ProbeTime now_ms, unsigned active,
                               const ProbeSample *sample) {
    ProbeTime age, offset;
    if (!p) return PROBE_UNAVAILABLE;
    if (p->result != PROBE_WAITING) return p->result;
    age = now_ms - p->started_ms;
    if (!active) return p->result = PROBE_STOPPED;
    if (age >= PROBE_WINDOW_MS)
        return p->result = p->last_offset_ms ? PROBE_EMPTY_OBSERVED : PROBE_NO_SAMPLE;
    if (!sample || !sample->center_slot) return PROBE_WAITING;
    /* Require a fresh scan strictly after arming. Unsigned subtraction
     * also handles a wrap of the millisecond counter within the window. */
    offset = sample->acquired_ms - p->started_ms;
    if (offset <= p->last_offset_ms || offset > age) return PROBE_WAITING;

    switch (sample->kind) {
    case SAMPLE_EMPTY:
        /* At least one empty observation says nothing about RF coverage
         * in the rest of the window. No negative capability claim. */
        p->last_offset_ms = offset;
        break;
    case SAMPLE_COLLISION:
        p->result = PROBE_AMBIGUOUS;
        break;
    case SAMPLE_SINGLE_A:
        p->result = classic_profile(sample->atqa, sample->final_sak, sample->id_bytes);
        break;
    default:
        p->result = PROBE_READER_ERROR;
        break;
    }
    return p->result;
}
