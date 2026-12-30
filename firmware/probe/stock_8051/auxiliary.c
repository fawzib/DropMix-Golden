/* C3410 PR03 auxiliary processor. All accesses to the external bus are
 * volatile, including repeated writes to a different latch address.
 * Register allocation is part of the calling convention on this chip.
 * The device functions of the individual address windows are unconfirmed. */
typedef unsigned char u8;
typedef unsigned short u16;
extern volatile u8 bus[65536]; /* xdata */

enum {
    mode = 0xe8, phase = 0x128, state = 0x138, compare_at = 0x170,
    counter = 0x1c0, reference = 0x1d8, flags = 0x1f0, pair = 0x200,
    delta = 0x2c0, limits = 0x300, page = 0x800
};

extern volatile _Bool event_c7; /* bit 0xc7 */
extern volatile _Bool event_d8; /* bit 0xd8 */
extern volatile _Bool event_dc; /* bit 0xdc */
extern volatile _Bool event_de; /* bit 0xde */
extern volatile _Bool event_c0; /* bit 0xc0 */
extern volatile _Bool event_c1; /* bit 0xc1 */
extern volatile _Bool event_c2; /* bit 0xc2 */
extern volatile _Bool event_c4; /* bit 0xc4 */
extern volatile _Bool event_c6; /* bit 0xc6 */
extern volatile _Bool ack_c7; /* bit 0xcf */
extern volatile _Bool ack_d8; /* bit 0xe8 */
extern volatile _Bool ack_dc; /* bit 0xec */
extern volatile _Bool ack_de; /* bit 0xee */
extern volatile _Bool ack_c0; /* bit 0xc8 */
extern volatile _Bool ack_c1; /* bit 0xc9 */
extern volatile _Bool ack_c2; /* bit 0xca */
extern volatile _Bool ack_c4; /* bit 0xcc */
extern volatile _Bool ack_c6; /* bit 0xce */
extern volatile _Bool bank_one; /* bit 0xd3 */
extern volatile _Bool bank_two; /* bit 0xd4 */
static _Bool have_limit; /* bit 0x00 */
static _Bool apply_mask; /* bit 0x01 */
static u8 snapshot; /* direct 0x21 */
static u8 request; /* direct 0x7f */

/* Bank zero. The high scratch byte persists across events. */
static u8 scratch; /* r0 */
static u8 scratch_high; /* r1 */
static u8 old_low; /* r2 */
static u8 old_high; /* r3 */
static u8 adjusted_low; /* r4 */
static u8 adjusted_high; /* r5 */
static u8 sample_hi; /* r6 */
static u8 sample_lo; /* r7 */

/* Bank one holds a signed 23-bit change extended to the counter width. */
static u8 change[4]; /* r0 */

/* Bank two holds the current limit request between callbacks. */
static u8 limit[5]; /* r0 */
static u8 remaining; /* r5 */
static u8 ref_low; /* r6 */
static u8 ref_high; /* r7 */

static void clear_state_bit(void);
static void dispatch_state(void);
static void adjust_pair(void);
static void save_pair(void);
static void compare_counters(void);
static void compare_samples(void);
static void merge_flags(void);
static void serve_request(void);
static void inspect_request(void);

void poll_events(void)
{
    request = 0;
    for (;;) {
        if (event_c7) {
            serve_request();
            ack_c7 = 1;
            ack_c0 = 0;
        }
        if (event_d8) {
            clear_state_bit();
            ack_d8 = 1;
            ack_d8 = 0;
        }
        if (event_dc) {
            dispatch_state();
            ack_dc = 1;
            ack_d8 = 0;
        }
        if (event_de) {
            merge_flags();
            ack_de = 1;
            ack_d8 = 0;
        }
        if (event_c0) {
            compare_counters();
            ack_c0 = 1;
            ack_c0 = 0;
        }
        if (event_c1) {
            save_pair();
            ack_c1 = 1;
            ack_c0 = 0;
        }
        if (event_c2) {
            adjust_pair();
            ack_c2 = 1;
            ack_c0 = 0;
        }
        if (event_c4) {
            compare_samples();
            ack_c4 = 1;
            ack_c0 = 0;
        }
        if (event_c6) {
            inspect_request();
            ack_c6 = 1;
            ack_c0 = 0;
        }
    }
}

static void clear_state_bit(void)
{
    u8 value;
    value = bus[state];
    value &= ~(1 << 4);
    bus[state] = value;
    bus[state + 7] = value;
}

static void dispatch_state(void)
{
    u8 value;
    value = bus[state];
    if (value == 0xc2 || value == 0xc3 || value == 0xc4 || value == 0xc6) {
        if (bus[mode] || bus[mode + 1])
            return;
        value = bus[0x60];
        if (value)
            value += 2;
        scratch = value;
        value = bus[0x258] + scratch;
        bus[0x218] = value;
        bus[0x21f] = value;
    }
}

static void adjust_pair(void)
{
    u8 value;
    u16 difference, sum;
    if (bus[mode] == 6) {
        bus[pair] = old_low;
        bus[pair + 1] = old_high;
        for (unsigned i = 2; i < 5; i++) {
            value = bus[pair + i];
            bus[pair + i] = value;
        }
        bus[pair + 6] = value;
    } else {
        scratch = bus[pair];
        difference = scratch - old_low;
        if ((u8)difference == 0) {
            scratch_high = bus[pair + 1];
            difference = scratch_high - old_high - (difference >> 15);
            if ((u8)difference == 0)
                return;
        }
        /* When the low bytes differ PR03 reuses the prior high byte. */
        difference = bus[reference] - old_low;
        adjusted_low = (u8)difference;
        difference = bus[reference + 1] - old_high - (difference >> 15);
        adjusted_high = (u8)difference;
        sum = adjusted_low + scratch;
        bus[reference] = (u8)sum;
        sum = adjusted_high + scratch_high + (sum >> 8);
        bus[reference + 1] = (u8)sum;
        bus[reference + 7] = (u8)sum;
    }
}

static void save_pair(void)
{
    u8 value;
    u16 difference;
    if (bus[flags] & 1) {
        scratch = bus[reference];
        if ((u8)(bus[compare_at] - scratch))
            goto capture;
        scratch = bus[reference + 1];
        if ((u8)(bus[compare_at + 1] - scratch))
            goto capture;
        value = bus[0x2f8] & 1;
        bus[0x2f8] = value;
        bus[0x2ff] = value;
    }
capture:
    scratch = bus[mode];
    old_low = bus[pair];
    if (scratch == 6)
        bus[pair] = 2;
    old_high = bus[pair + 1];
    if (scratch == 6) {
        value = 0;
        bus[pair + 1] = value;
        for (unsigned i = 2; i < 5; i++) {
            value = bus[pair + i];
            bus[pair + i] = value;
        }
        bus[pair + 6] = value;
    }

    value = bus[flags];
    if (!(value & 2))
        return;
    bank_one = 1;
    bus[flags] = value;
    bus[flags + 1] = bus[flags + 1];
    value = bus[flags + 2] & 0x0b;
    bus[flags + 2] = value;
    bus[flags + 7] = value;
    change[0] = bus[delta];
    change[1] = bus[delta + 1];
    value = bus[delta + 2];
    if (value & 0x40) {
        value |= 1 << 7;
        change[2] = value;
        change[3] = 0xff;
    } else {
        value &= ~(1 << 7);
        change[2] = value;
        change[3] = 0;
    }
    for (unsigned i = 0; i < 5; i++)
        bus[delta + i] = 0;
    bus[delta + 6] = 0;

    difference = 0;
    for (unsigned i = 0; i < 6; i++) {
        difference = bus[counter + i] - change[i < 3 ? i : 3] - (difference >> 15);
        bus[counter + i] = (u8)difference;
    }
    bus[counter + 6] = (u8)difference;
    bank_one = 0;
}

static void compare_counters(void)
{
    u8 value;
    u16 difference;
    scratch = bus[reference];
    if ((u8)(bus[compare_at] - scratch))
        goto inspect;
    scratch = bus[reference + 1];
    if ((u8)(bus[compare_at + 1] - scratch))
        goto inspect;
    for (unsigned i = 0; i < 6; i++) {
        value = bus[0x1a0 + i];
        bus[0x1a0 + i] = value;
    }
    bus[0x22f] = value;

inspect:
    if (bus[phase] != 0xca)
        goto ignore;
    if (!have_limit) {
        value = bus[limits];
        if (!value)
            goto ignore;
        bank_two = 1;
        limit[0] = value;
        bus[limits] = 0;
        for (unsigned i = 1; i < 5; i++)
            limit[i] = bus[limits + i];
        bus[limits + 6] = limit[4];
        have_limit = 1;
    }
    bank_two = 1;
    ref_low = bus[reference];
    ref_high = bus[reference + 1];
    difference = 0;
    difference = limit[2] - ref_low - (difference >> 15);
    remaining = (u8)difference;
    difference = limit[3] - ref_high - (difference >> 15);
    if (difference & 0x80)
        goto expired;
    if ((u8)difference)
        remaining = 0xff;

    /* Saturate both operands, then apply the requested upper bound. */
    ref_high = bus[pair];
    if (bus[pair + 1])
        ref_high = 0xff;
    if (!ref_high)
        goto leave;
    value = remaining > ref_high ? ref_high : remaining;
    remaining = value;
    if (remaining < limit[4])
        goto store;
    remaining = limit[4];
    goto store;

ignore:
    return;
expired:
    have_limit = 0;
    apply_mask = 1;
    remaining = 0;
store:
    bus[pair] = remaining;
    bus[pair + 1] = 0;
    for (unsigned i = 2; i < 5; i++) {
        value = bus[pair + i];
        bus[pair + i] = value;
    }
    bus[pair + 6] = value;
leave:
    bank_two = 0;
}

static void compare_samples(void)
{
    u8 value;
    u16 difference;
    if (bus[phase] != 0x45)
        return;
    value = bus[0];
    bus[0] = value;
    sample_lo = value;
    value = bus[1];
    bus[1] = value;
    sample_hi = value;
    adjusted_high = bus[0x80];
    adjusted_low = bus[0x81];
    difference = sample_lo - adjusted_high;
    difference = sample_hi - adjusted_low - (difference >> 15);
    if (difference & 0x80)
        bus[0x87] = (u8)difference;
}

static void merge_flags(void)
{
    u8 value;
    if (apply_mask) {
        apply_mask = 0;
        bank_two = 1;
        bus[flags] |= limit[0];
        bus[flags + 1] = bus[flags + 1];
        value = bus[flags + 2];
        bus[flags + 2] = value;
        bus[flags + 7] = value;
        bank_two = 0;
    }
    if (!(bus[mode] & 4))
        return;
    value = bus[state];
    if (value == 0xca || value == 0xc9 || value == 0xcb ||
            value == 0xcc || value == 0xcd || value == 0xaf) {
        bus[flags] |= 4;
        bus[flags + 1] = bus[flags + 1];
        value = bus[flags + 2];
        bus[flags + 2] = value;
        bus[flags + 7] = value;
        value = bus[mode];
        value &= ~(1 << 6);
        bus[mode] = value;
        value = bus[mode + 1];
        bus[mode + 1] = value;
        bus[mode + 7] = value;
    }
}

static void serve_request(void)
{
    u8 value;
    if (!request)
        goto check_flags;
    bus[phase] = 0x4b;
    bus[phase + 7] = 0x4b;
    request = 0;
    value = bus[0x280];
    scratch = (value << 2) | (value >> 6);
    value = bus[0x240] | scratch;
    bus[0xf0] = value;
    bus[0xf7] = value;
    bus[0x1a8] = bus[0x298];
    for (unsigned i = 1; i < 6; i++) {
        value = bus[0x1a8 + i];
        bus[0x1a8 + i] = value;
    }
    bus[0x1ae] = value;
finish:
    return;

check_flags:
    if (apply_mask)
        goto finish;
    if (bus[phase] != 0xca)
        goto finish;
    snapshot = bus[0x249];
    if (!(bus[0x38] & 1)) {
        if (snapshot & 4)
            goto finish;
    } else {
        if (!(snapshot & 4))
            goto finish;
    }
    for (unsigned i = 0; i < 3; i++)
        bus[delta + i] = 0;
    for (unsigned i = 3; i < 7; i++)
        bus[delta + i] = 0xff;
    goto finish;
}

static void inspect_request(void)
{
    u8 value;
    u16 offset;
    if ((bus[state] & 0xfe) != 0xca)
        return;
    scratch_high = bus[0x270];
    if (!(~bus[page + scratch_high] & 3))
        return;
    value = bus[0x60];
    if (!value)
        return;
    offset = value + 2;
    scratch = (u8)offset;
    value = bus[0x278];
    if (!value)
        return;
    /* This comparison also consumes the carry from the offset addition. */
    if ((u8)(value - scratch - (offset >> 8)))
        return;
    bus[0x278] = 0x47;
    value = bus[flags + 1];
    if (value & 0x40)
        return;
    bus[phase + 7] = value;
    bus[0x40] = 0;
    bus[0x47] = 0;
    bus[page + scratch_high] &= 0xef;
    request = 0xff;
}
