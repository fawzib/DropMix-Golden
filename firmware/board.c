#include "board.h"
#include "probe/classic_probe.h"
#include <limits.h>
#include <string.h>

/* The C3410 build uses only the SLRC610 entry point. Keep the portable
 * test driver available for independently verified multi-protocol readers. */
#ifdef GOLDEN_SLRC610_ONLY
#define ALLOW_TYPE_A 0
#else
#define ALLOW_TYPE_A 1
#endif

static BoardIO io;
static Golden state;
static bool initialized, enabled, updating, stopped, suppress_button, writer;
#ifdef GOLDEN_RESIDENT
/* Only the C3410 entry point is linked in the packed hardware profile. */
static const bool slrc610=true;
#else
static bool slrc610;
#endif
static bool gatt_active, resume_play, owner_bound;
static uint16_t gatt_owner;
static uint32_t owner_generation;
static uint16_t caps;
static uint16_t write_capacity;
static Octet report[INV_LENGTH];
static uint16_t sequence;
static uint32_t scan_barrier;
static bool has_report;
#ifdef GOLDEN_SURVEY
/* Zero for a clear board, 1..5 for a lone candidate, 6 for an
 * ambiguous scan. This selects a slot to inspect, never a write grant. */
static uint16_t native_target;
#endif
static const Octet *pending_frame;
static unsigned pending_length;
static bool (*finish_frames)(void);
static bool reader_fault, services_offline, timed;
static uint32_t radio_start;
static uint32_t game_token;

bool board_frame_cleanup(bool (*finish)(void)) {
    if (!pending_frame || finish_frames || !finish || !enabled || updating) return false;
    finish_frames=finish;
    return true;
}

static bool release_frames(void) {
    if (!finish_frames) return true;
    bool (*finish)(void)=finish_frames;
    finish_frames=NULL;
    if (!finish()) {
        board_reader_fault(radio_start);
        return false;
    }
    return enabled && !updating;
}

/* The UI and BoardIO use physical slot order. A normal game scan
 * already owns the antenna and keeps its own reversed wire index. */
unsigned board_frame_slot(void) {
#ifdef GOLDEN_SURVEY
    /* The cached report is invalid throughout writing. Its marker is
     * rewritten on every read. Reuse this word for the selected antenna
     * so the UI's target slot stays fixed throughout the sweep. */
    return writer ? report[0] : SLOTS;
#else
    return writer ? state.slot : SLOTS;
#endif
}

bool board_frame_live(const Octet *tx, unsigned length, uint32_t now) {
    if (!enabled || updating || !tx || tx!=pending_frame || length!=pending_length)
        return false;
    if (!timed) { radio_start=now; timed=true; }
    /* Limit the complete series of frames in a single tick or play lookup.
     * Never extend the budget by dividing a scan into more commands. */
    if (now-radio_start>=350u) return false;
#ifdef GOLDEN_SURVEY
    if (state.phase==PLAY) return tx[1]!=0x21 && tx[1]!=2 && tx[1]!=0x26;
#else
    if (state.phase==PLAY) return tx[1]!=0x21;
#endif
    if (!writer || state.slot>=SLOTS || state.phase>=RESULT || golden_expired(&state,now)) return false;
    return tx[1]!=0x21 || (state.phase==WRITE && state.touched);
}

static bool valid_octets(const Octet *p, unsigned n);

/* Reject malformed lengths before visiting a single reply word. The
 * reader's silence sentinel carries no bytes and is handled separately. */
static unsigned exchange(const Octet *tx, unsigned size, Octet *rx, unsigned capacity) {
    if (!enabled || !io.exchange_v || pending_frame || !tx || size<2) return 0;
    pending_frame=tx;
    pending_length=size;
    unsigned n=io.exchange_v(tx,size,rx,capacity);
    pending_frame=NULL;
    pending_length=0;
    if (!enabled || updating || state.phase==RESULT) return 0;
#ifdef GOLDEN_SURVEY
    if (n==GOLDEN_V_SILENT) return n;
#endif
    return n<=capacity && valid_octets(rx,n) ? n : 0;
}

/* Sorted printed IDs stay in the program image, with no dependence on a
 * phone, current swaps, unlocked cards or a 64 KiB table in RAM. */
bool board_catalog_id(uint16_t printed) {
#ifdef GOLDEN_SLRC610_ONLY
    /* Two increments per word. A zero continues the same gap by 255.
     * Never accept the intermediate value as a printed ID. */
    static const uint16_t gaps[]={
#include "catalog_packed.inc"
    };
    uint16_t id=0;
    for (unsigned i=0;i<sizeof gaps/sizeof gaps[0];++i) {
        unsigned a=gaps[i]>>8, b=gaps[i]&255u;
        id+=a ? a : 255u;
        if (a && id>=printed) return id==printed;
        id+=b ? b : 255u;
        if (b && id>=printed) return id==printed;
    }
    return false;
#else
    static const uint16_t ids[]={
#include "catalog.inc"
    };
    unsigned lo=0, hi=sizeof ids / sizeof ids[0];
    while (lo<hi) {
        unsigned mid=lo+(hi-lo)/2;
        if (ids[mid]==printed) return true;
        if (ids[mid]<printed) lo=mid+1;
        else hi=mid;
    }
    return false;
#endif
}

static bool known_id(uint16_t id) {
#ifdef GOLDEN_SURVEY
    return board_catalog_id(id);
#else
    return (!slrc610 || board_catalog_id(id)) && (!io.known || io.known(id));
#endif
}

static void clear_report(uint32_t now) {
    has_report=false;
    scan_barrier=now;
}

#ifdef GOLDEN_RESIDENT
static bool scan_expired(uint32_t now) {
    return now-scan_barrier>=3000u;
}

/* Called inside the same serialized native scan. PR03 orders its five
 * counts and five results from the right. This diagnostic covers only
 * accepted game records. Silence cannot establish an empty RF field. */
void board_pr03_scan_start(uint32_t now) {
    clear_report(now);
}

void board_pr03_observe(const uint16_t slots[10], uint16_t mask, uint16_t mapped, uint32_t now) {
    if (!enabled || state.phase!=PLAY || !mask || mask>31 || scan_expired(now)) return;
#ifdef GOLDEN_SURVEY
    unsigned target=0;
#endif
    for (unsigned w=0;w<SLOTS;++w) {
        unsigned n=slots[w], code=slots[w+SLOTS], family=0;
        if (!(mask&1u)) n=INV_UNOBSERVED;
        else if (n>35 || (code && (code!=0xa003 || n)) ||
                 ((mapped&1u) && n!=1)) n=INV_ERROR;
        else if (n) family=(mapped&1u) ? INV_V : INV_MODE3;
#ifdef GOLDEN_SURVEY
        if (n) target=n==1 && !target ? SLOTS-w : SLOTS+1;
#endif
        report[12-2*w]=(Octet)n;
        report[13-2*w]=(Octet)family;
        mask>>=1;
        mapped>>=1;
    }
#ifdef GOLDEN_SURVEY
    native_target=target;
#endif
    ++sequence;
    has_report=true;
}

bool board_read_report(Octet out[INV_LENGTH], uint32_t now, bool owner_connected) {
    if (!enabled || !owner_connected || !out || state.phase!=PLAY) return false;
    if (!has_report || scan_expired(now)) {
        has_report=false;
        for (unsigned i=4;i<INV_LENGTH;i+=2) {
            report[i]=INV_UNOBSERVED;
            report[i+1]=0;
        }
    }
    report[0]=0x47;
    report[1]=3; /* Game results. Never interpret these as a raw RF survey. */
    report[2]=sequence>>8;
    report[3]=sequence&255;
    memcpy(out,report,INV_LENGTH);
    return true;
}
#else
bool board_observe(const BoardSlot slots[INV_SLOTS], uint32_t started, uint32_t now) {
    if (!enabled || state.phase!=PLAY || !slots || now-started>=3000u ||
        started==scan_barrier || started-scan_barrier>UINT32_MAX/2) return false;
    clear_report(started);
    InventorySlot summary[INV_SLOTS];
    for (unsigned i=0; i<INV_SLOTS; ++i) {
        const BoardSlot *s=slots+i;
        summary[i]=s->tags;
        if (slrc610 && (s->tags.technologies & (INV_A|INV_B|INV_F))) return false;
        if (s->tags.technologies & INV_CLASSIC_PROFILE) return false;
        if (!s->id_bytes && !s->atqa && !s->final_sak) continue;
        if (!ALLOW_TYPE_A || s->tags.count!=1 || s->tags.technologies!=INV_A) return false;
        ProbeResult p=classic_profile(s->atqa,s->final_sak,s->id_bytes);
        if (p==PROBE_CLASSIC_1K_PROFILE) summary[i].technologies |= INV_CLASSIC_PROFILE;
        else if (p!=PROBE_OTHER_A) {
            summary[i].count=p==PROBE_AMBIGUOUS ? INV_COLLISION : INV_ERROR;
            summary[i].technologies=0;
        }
    }
    if (!inventory_report((uint16_t)(sequence+1u),summary,report)) return false;
    ++sequence;
    has_report=true;
    return true;
}

bool board_read_report(Octet out[INV_LENGTH], uint32_t now, bool owner_connected) {
    if (!enabled || !owner_connected || !out || state.phase!=PLAY) return false;
    if (has_report && now-scan_barrier<3000u) memcpy(out,report,INV_LENGTH);
    else {
        /* A client can establish a baseline before the first scan. A read
         * never advances the sequence or reports an unobserved slot as empty. */
        InventorySlot missing[INV_SLOTS];
        for (unsigned i=0; i<INV_SLOTS; ++i) missing[i]=(InventorySlot){INV_UNOBSERVED,0};
        return inventory_report(sequence,missing,out)!=0;
    }
    return true;
}

#endif

static uint16_t u16(const Octet *b) {
    return (uint16_t)((uint16_t)b[0]<<8 | b[1]);
}
static void put16(Octet *out, uint16_t v) {
    out[0]=(Octet)(v>>8);
    out[1]=(Octet)(v & 255u);
}

static bool valid_octets(const Octet *p, unsigned n) {
#if UCHAR_MAX > 255
    for (unsigned i=0; i<n; ++i) if (p[i]>255u) return false;
#else
    (void)p;
    (void)n;
#endif
    return true;
}

static Presence ndef_profile(const Field *f) {
    if (f->capacity<45 || !valid_octets(f->uid,8)) return UNSAFE;
    if ((caps & CAP_TYPE5) && f->kind==NDEF_TYPE5 && f->uid_length==8
        && f->uid[7]==0xe0 && f->uid[6]!=0 && f->uid[6]!=255) return ONE_TYPE5;
    if (ALLOW_TYPE_A && (caps & CAP_TYPE2) && f->kind==NDEF_TYPE2 && f->uid_length==7
        && f->uid[0]==4 && !f->uid[7]) return ONE_TYPE2;
    if (ALLOW_TYPE_A && (caps & CAP_CLASSIC) && f->kind==NDEF_CLASSIC_1K && f->uid_length==4
        && !f->uid[4] && !f->uid[5] && !f->uid[6] && !f->uid[7]) return ONE_CLASSIC;
    return UNSAFE;
}

static bool can_write(Presence profile) {
    return (ALLOW_TYPE_A && profile==ONE_TYPE2 && (caps & WRITE_TYPE2))
        || (profile==ONE_TYPE5 && (caps & WRITE_TYPE5))
        || (profile==ONE_COMPACT_V && (caps & WRITE_COMPACT_V))
        || (profile==ONE_ILTM && (caps & WRITE_ILTM))
        || (ALLOW_TYPE_A && profile==ONE_CLASSIC && (caps & WRITE_CLASSIC));
}

static Presence compact_profile(const Field *f) {
    if (!valid_octets(f->uid,8)) return UNSAFE;
    if ((caps & CAP_COMPACT_V) && f->kind==DEDICATED_V && f->uid_length==8
        && f->uid[7]==0xe0 && f->uid[6]!=0 && f->uid[6]!=255
        && f->capacity>=COMPACT_BYTES && f->capacity%4==0 && !golden_slix2(f->uid))
        return ONE_COMPACT_V;
    if ((caps & CAP_ILTM) && f->kind==ILTM_USER && f->uid_length==6
        && !f->uid[6] && !f->uid[7] && f->capacity==64) return ONE_ILTM;
    return UNSAFE;
}

/* This predicate covers the raw 316-byte layout only. A mapped SLIX2
 * can still use mapped_eligible and the full Type 5 permission checks. */
#if GOLDEN_MAPPED_ONLY
#define slix2_eligible(f) ((void)(f), false)
#else
static bool slix2_eligible(const Field *field) {
    return (caps & CAP_V) && field->kind==SLIX2 && field->uid_length==8 && field->capacity==USER_BYTES
        && valid_octets(field->uid,8) && golden_slix2(field->uid);
}
#endif

static bool mapped_eligible(const Field *f) {
    return (caps & CAP_V4) && f->kind==MAPPED_V4 && f->uid_length==8 &&
        valid_octets(f->uid,8) && f->uid[7]==0xe0 && f->uid[6] && f->uid[6]!=255 &&
        f->capacity>=MAPPED_BYTES && !(f->capacity%4);
}

#ifndef GOLDEN_SURVEY
static Presence inventory(Octet slot, Octet uid[8]) {
    Field f[SLOTS];
    memset(f,0,sizeof f);
    for (unsigned i=0; i<SLOTS; i++) f[i].kind=OTHER; // Require explicit empty observations.
    if (slot>=SLOTS || !io.inventory(f) || !enabled) return UNSAFE;
    for (unsigned i=0; i<SLOTS; i++)
        if (i!=slot && f[i].kind!=NO_TAG) return UNSAFE;
    if (f[slot].kind==NO_TAG) return EMPTY;
    if (!f[slot].writable) return UNSAFE;
    memcpy(uid,f[slot].uid,8);
    if ((caps & WRITE_V) && slix2_eligible(&f[slot])) return ONE_SLIX2;
    if (state.profile==ONE_MAPPED_V4 && write_capacity!=f[slot].capacity) return UNSAFE;
    write_capacity=f[slot].capacity;
    if ((caps & WRITE_V4) && mapped_eligible(&f[slot])) return ONE_MAPPED_V4;
    if (GOLDEN_MAPPED_ONLY) return UNSAFE;
    Presence profile=ndef_profile(&f[slot]);
    if (profile==UNSAFE) profile=compact_profile(&f[slot]);
    return can_write(profile) ? profile : UNSAFE;
}

#endif

/* Confirm public page status separately from the individual block locks.
 * For other dedicated V models the platform must check all permissions
 * before reporting writable. PLAY never requests write permissions. */
static bool permitted_v(const Octet uid[8], Octet first, Octet end) {
    if (state.phase==PLAY || uid[6]!=4) return true;
    Octet cmd[13], response[MAPPED_BYTES/4];
    cmd[0]=0x22;
    cmd[2]=4;
    memcpy(cmd+3,uid,8);
    if (golden_slix2(uid)) {
#ifdef GOLDEN_SURVEY
        /* SLIX2 exposes 79 data blocks plus a separate counter. */
        if (write_capacity!=316 && write_capacity!=320) return false;
#endif
        cmd[1]=0xab;  /* SL2S2602, Get NXP System Information */
        return exchange(cmd,11,response,8)==8 &&
               !response[0] && !response[2];
    }
#ifdef GOLDEN_SURVEY
    /* Only the mapped window is linked. Unknown NXP models need
     * their own permission checks before they can be admitted. */
    (void)first;
    (void)end;
    /* NXP SL2S2602 table 8 reserves type 01 bits 37/36 = 11.
     * SLIX-S is type 02 and uses bit 37 only. */
    if (uid[5]==1) return (uid[4]&0x18)==0x10 && write_capacity==112;
    if (uid[5]!=2 || !(uid[4]&0x10) || write_capacity!=160) return false;
    const unsigned size=MAPPED_BYTES/4;
    cmd[11]=1;
#else
    if (uid[5]!=2 || !(uid[4]&0x10)) return true;
    /* SLIX-S tables 31-34. The count on the wire is one less than
     * the block count. Short replies cannot establish permission. */
    if (end<=first || end-first>=MAPPED_BYTES/4) return false;
    unsigned size=1u+end-first;
    cmd[11]=first;
#endif
    cmd[1]=0xb8;
    cmd[12]=(Octet)(size-2u);
    if (exchange(cmd,13,response,size)!=size)
        return false;
    for (unsigned i=0;i<size;++i) if (response[i]) return false;
    return true;
}

/* ISO 15693 option bit requests one security byte per four-byte block.
 * The platform owns the RF CRC, antenna and finite hardware timeout. */
static bool read_block(const Octet uid[8], Octet block, Octet *dst, bool require_write, unsigned count) {
#ifdef GOLDEN_SURVEY
    /* The only multi-block frames are the two halves of a mapped body.
     * Option 1 includes an individual status octet before each block. */
    Octet cmd[12], response[31];
    cmd[0]=0x62;
    cmd[1]=0x20;
    if (count==6) { cmd[1]=0x23; cmd[11]=5; }
    else if (count!=1) return false;
#else
    Octet cmd[11]={0x62,0x20}, response[6];
    if (count!=1) return false;
#endif
    memcpy(cmd+2,uid,8);
    cmd[10]=block;
    unsigned expected=1+5*count;
    unsigned n=exchange(cmd,count==1 ? 11 : 12,response,expected);
    if (n!=expected || response[0]) return false;
    const Octet *p=response+1;
    while (count--) {
        if (*p>(require_write ? 0u : 1u)) return false;
        memcpy(dst,p+1,4);
        p+=5;
        dst+=4;
    }
    return true;
}

/* Read in groups of up to eight blocks. Option 1 requests security status.
 * Never address the counter, password, lock configuration, or any system page. */
static bool read_many(const Octet uid[8], unsigned first, unsigned end, Image data) {
    Octet cmd[12]={0x62,0x23}, response[41];
    if (first>=end || end>IMAGE_BYTES/4) return false;
    memcpy(cmd+2,uid,8);
    for (unsigned b=first; b<end; b+=8) {
        unsigned count=(end-b)<8 ? end-b : 8;
        cmd[10]=(Octet)b;
        cmd[11]=(Octet)(count-1);
        unsigned n=exchange(cmd,sizeof cmd,response,sizeof response);
        if (n!=1+count*5 || response[0]!=0) return false;
        for (unsigned j=0; j<count; j++) {
            /* A readable locked block can play, never enter a write. */
            if (response[1+5*j]>(state.phase==PLAY ? 1u : 0u)) return false;
            memcpy(data+4*(b+j),response+2+5*j,4);
        }
    }
    return true;
}

/* A locked CC is acceptable because block zero is never written. Use
 * multiple reads only for an independently mapped tag with MBREAD, a
 * recognized layout and documented Option 1 per-block status. */
static bool read_mapped(const Octet uid[8], uint16_t capacity, Image data) {
    bool writing=state.phase!=PLAY;
    /* Mapped snapshots replace every byte on success. Only the longer
     * portable image has a tail that must be cleared for comparison. */
    if (IMAGE_BYTES>MAPPED_BYTES) memset(data,0,IMAGE_BYTES);
    if (!read_block(uid,0,data,false,1) || data[0]!=0xe1 ||
        (data[1]!=0x40 && (writing || (data[1]!=0x42 && data[1]!=0x43))) ||
        data[2]<6 || 4u+8u*data[2]>capacity || data[3]>1 ||
        !permitted_v(uid,1,MAPPED_BYTES/4)) return false;
#ifndef GOLDEN_SURVEY
    bool slix=uid[6]==4 && uid[5]==1 && (uid[4]&0x18)==0x10 && capacity==112;
    if (data[3]==1 && (slix || (golden_slix2(uid) && capacity==USER_BYTES))) {
        if (!read_many(uid,1,MAPPED_BYTES/4,data)) return false;
    } else
#endif
    {
        unsigned count=1;
#ifdef GOLDEN_SURVEY
        /* Playback never asks for write permissions. Check model and
         * capacity here too before using the tag's multiple-read bit. */
        if (data[3]==1 && uid[6]==4 && uid[5]==1 &&
            (((uid[4]&0x18)==0x10 && capacity==112) ||
             ((uid[4]&0x18)==8 && (capacity==316 || capacity==320)))) count=6;
#endif
        for (unsigned i=1;i<MAPPED_BYTES/4;i+=count)
            if (!read_block(uid,(Octet)i,data+4*i,writing,count)) return false;
    }
    /* Only gameplay requires a Golden message. Overwrite permission and
     * data geometry come from the tag, never from the old payload. */
    return true;
}

/* One unmasked, high-rate inventory. The reader handles both CRCs.
 * A missing, partial or collided reply never means the antenna is empty. */
#ifdef GOLDEN_SURVEY
static unsigned listen_v(Octet first[10]) {
    static const Octet request[3]={0x26,0x01,0};
    return exchange(request,3,first,10);
}

static bool valid_inventory(const Octet reply[10]) {
    return !reply[0] && reply[9]==0xe0 && reply[8] && reply[8]!=255;
}

static bool poll_v(Octet reply[10]) {
    return listen_v(reply)==10 && valid_inventory(reply);
}
#else
static bool poll_v(Octet reply[10]) {
    const Octet inventory_cmd[3]={0x26,0x01,0};
    return exchange(inventory_cmd,3,reply,10)==10 && valid_octets(reply,10) &&
           !reply[0] && reply[9]==0xe0 && reply[8] && reply[8]!=255;
}
#endif

/* Both play and writing require the complete standard Get System
 * Information layout. The DSFID and UID must match the live inventory.
 * The two memory dimensions in the response are zero based. */
static uint16_t geometry_v(const Octet first[10]) {
    Octet response[15], cmd[10];
    cmd[0]=0x22;
    cmd[1]=0x2b;
    memcpy(cmd+2,first+2,8);
    if (exchange(cmd,10,response,15)!=15 ||
        response[0] || response[1]!=15 || !golden_equal(response+2,first+2,8) ||
        response[10]!=first[1] || response[13]!=3 || response[12]<MAPPED_BYTES/4-1)
        return 0;
    return (uint16_t)(4u*(response[12]+1u));
}

#ifdef GOLDEN_SURVEY
/* During a writer sweep, address the one responding NXP tag, listen
 * again without dropping the field, and return it to Ready before any
 * data access. A silent neighbour or identical UID is undetectable.
 * Never infer that a separate native record belongs to this sticker. */
bool golden_pr03_approve_v(Octet slot,const Octet uid[8],uint16_t capacity) {
    /* inventory() has already validated the slot and geometry. */
    (void)capacity;
    if (uid[6]!=4 || (uid[5]!=1 && uid[5]!=2) ||
        (native_target && report[5+2*slot]!=INV_V)) return false;
    Octet cmd[10], reply[10];
    cmd[0]=0x22;
    cmd[1]=2;
    memcpy(cmd+2,uid,8);
    bool alone=exchange(cmd,10,reply,1)==GOLDEN_V_SILENT &&
               listen_v(reply)==GOLDEN_V_SILENT;
    /* Even unexpected activity during the second listen needs cleanup.
     * The live lease, deadline and mailbox checks still apply. */
    cmd[1]=0x26;
    return exchange(cmd,10,reply,1)==1 && alone && poll_v(reply) &&
           golden_equal(reply+2,uid,8);
}

/* Hold the same reservation across the four neighbours and the target.
 * Only a clean listen authorizes the next antenna. Release at tick exit
 * even if the scan fails before reaching the selected slot. */
static Presence inventory(Octet slot,Octet uid[8]) {
    Octet first[10];
    if (slot>=SLOTS || !io.approve_v) return UNSAFE;
    for (unsigned i=0;i<SLOTS;++i) {
        if (i==slot) continue;
        report[0]=i;
        unsigned result=listen_v(first);
        if (result!=GOLDEN_V_SILENT) return UNSAFE;
    }
    report[0]=slot;
    unsigned result=listen_v(first);
    /* A recent game observation followed by silence is inconclusive.
     * Report this attempt as unsuccessful, never as a lock. */
    if (result==GOLDEN_V_SILENT) return native_target ? UNSAFE : EMPTY;
    if (result!=10 || !valid_inventory(first)) return UNSAFE;
    uint16_t size=geometry_v(first);
    if (!size || (state.profile==ONE_MAPPED_V4 && write_capacity!=size)) return UNSAFE;
    memcpy(uid,first+2,8);
    if (!io.approve_v(slot,uid,size) || !enabled || updating) return UNSAFE;
    write_capacity=size;
    return ONE_MAPPED_V4;
}
#endif

/* Repeat the selected antenna check before each individual block write.
 * The five-slot sweep and the permission checks are separate. */
static bool same_target_v(const Octet uid[8]) {
    Octet first[10];
    return poll_v(first) && golden_equal(first+2,uid,8) && geometry_v(first)==write_capacity;
}

static bool read_v(const Octet uid[8], Image data) {
    if (state.profile==ONE_MAPPED_V4)
#ifdef GOLDEN_SURVEY
        /* inventory() just matched this UID and geometry on the last
         * antenna of this tick. Use only that open window. Block reads
         * are addressed, and write_v polls again before every write. */
        return (caps & CAP_V4) && finish_frames && report[0]==state.slot &&
               read_mapped(uid,write_capacity,data);
#else
        return (caps & CAP_V4) && same_target_v(uid) && read_mapped(uid,write_capacity,data);
#endif
    return !GOLDEN_MAPPED_ONLY && (caps & CAP_V) && golden_slix2(uid) && permitted_v(uid,0,79) &&
           read_many(uid,0,79,data);
}

static bool write_block(const Octet uid[8], Octet block, const Octet data[4]) {
    Octet cmd[15], response[2];
    cmd[0]=0x22;
    cmd[1]=0x21;
    memcpy(cmd+2,uid,8);
    cmd[10]=block;
    memcpy(cmd+11,data,4);
    return exchange(cmd,sizeof cmd,response,sizeof response)==1 && response[0]==0;
}

static bool write_v(const Octet uid[8], Octet block, const Octet data[4]) {
    if (!enabled || state.phase!=WRITE) return false;
    if (state.profile==ONE_MAPPED_V4) {
        if (!(caps & WRITE_V4) || !block || block>=MAPPED_BYTES/4 || !same_target_v(uid)) return false;
#ifdef GOLDEN_SURVEY
        /* work contains the last verified snapshot. Each destination is
         * written once, except block 1 which is re-read after staging.
         * Recheck the current CC, protection and addressed bytes even
         * on intermediate ticks that do not take a full snapshot. */
        Octet live[4];
        if (!read_block(uid,0,live,false,1) || !golden_equal(live,state.work,4) ||
            !permitted_v(uid,1,MAPPED_BYTES/4) || !read_block(uid,block,live,true,1) ||
            !golden_equal(live,state.work+4*block,4)) return false;
        /* Reserve 40 ms of the 350 ms window for the command, tag
         * programming, reply and cleanup. Never extend the deadline. */
        uint32_t tick;
        if (!io.current(&tick) || tick-radio_start>=310u) return false;
#endif
    } else if (GOLDEN_MAPPED_ONLY || !(caps & WRITE_V) || block>=79 || !golden_slix2(uid)) return false;
    return write_block(uid,block,data);
}

static bool read_message(Presence profile, const Octet uid[8], Octet *data, uint16_t capacity, uint16_t *n) {
    bool supported=(ALLOW_TYPE_A && profile==ONE_TYPE2 && (caps & CAP_TYPE2))
        || (profile==ONE_TYPE5 && (caps & CAP_TYPE5))
        || (ALLOW_TYPE_A && profile==ONE_CLASSIC && (caps & CAP_CLASSIC));
    if (state.phase!=PLAY && write_capacity<capacity) capacity=write_capacity;
    return supported && io.read_ndef(profile,uid,data,capacity,n) && enabled &&
           *n<=capacity && valid_octets(data,*n);
}

static bool write_message(Presence profile, const Octet uid[8], const Octet *data, uint16_t n) {
    return enabled && n<=write_capacity && can_write(profile) && io.write_ndef(profile,uid,data,n);
}

static bool current_owner(uint32_t *now) {
    if (!io.current(now)) board_disconnected(*now);
    return enabled;
}

static bool read_compact(Presence profile, const Octet uid[8], Octet *bytes) {
    if (!enabled) return false;
    if (profile==ONE_ILTM && (caps & CAP_ILTM)) {
        uint16_t words[6];
        if (io.iltm_read(uid,words)!=6 || !enabled) return false;
        for (unsigned i=0;i<6;i++) put16(bytes+2*i,words[i]);
        return true;
    }
    if (profile!=ONE_COMPACT_V || !(caps & CAP_COMPACT_V) || !permitted_v(uid,0,3)) return false;
    for (Octet i=0;i<3;i++)
        if (!read_block(uid,i,bytes+4*i,state.phase!=PLAY,1)) return false;
    return true;
}

static bool write_compact(Presence profile, const Octet uid[8], Octet unit, const Octet *bytes) {
    if (!enabled || !can_write(profile)) return false;
    if (profile==ONE_ILTM) return unit<6 && io.iltm_write(uid,unit,u16(bytes));
    if (profile!=ONE_COMPACT_V || unit>=3) return false;
    return write_block(uid,unit,bytes);
}

static Reader radio={inventory,read_v,write_v,
                     GOLDEN_MAPPED_ONLY ? NULL : read_message,
                     GOLDEN_MAPPED_ONLY ? NULL : write_message,current_owner,
                     GOLDEN_MAPPED_ONLY ? NULL : read_compact,
                     GOLDEN_MAPPED_ONLY ? NULL : write_compact};

static uint16_t read_in_window(const Field *f) {
    if (!enabled || state.phase!=PLAY || !f) return 0;
    uint16_t id=0;
    /* State transitions are serialized. No pending writer can need this
     * buffer during PLAY. Never hold a full tag image on the user stack. */
    Octet *data=state.work;
    if (slix2_eligible(f)) {
        if (read_v(f->uid,data)) id=golden_read(data);
    } else if (mapped_eligible(f)) {
        if (read_mapped(f->uid,f->capacity,data)) id=golden_mapped_id(data);
    } else if (GOLDEN_MAPPED_ONLY) return 0;
    else if (f->kind==DEDICATED_V || f->kind==ILTM_USER) {
        if (read_compact(compact_profile(f),f->uid,data)) id=golden_read_compact(data);
    } else {
        Presence profile=ndef_profile(f);
        if (profile==UNSAFE) return 0;
        uint16_t n=UINT16_MAX;
        uint16_t limit=f->capacity<IMAGE_BYTES ? f->capacity : IMAGE_BYTES;
        if (read_message(profile,f->uid,data,limit,&n)) id=golden_read_ndef(data,n);
    }
    if (!enabled || !id || !known_id(id)) return 0;
    return enabled ? id : 0; /* The lookup may have delivered an update or disconnect. */
}

static uint16_t read_sticker(const Field *f) {
    uint16_t id=read_in_window(f);
    return release_frames() ? id : 0;
}

uint16_t board_sticker_id(const Field *f) {
    timed=false;
    return read_sticker(f);
}

uint16_t board_game_card(const Field *selected, uint16_t original_id) {
    if (!selected || updating || state.phase!=PLAY) return 0;
    if (selected->kind==ORIGINAL) return original_id;
    if (original_id) return 0; /* Conflicting classification. */
    return board_sticker_id(selected);
}

/* Only the caller's entry storage is external. A token copy always uses the
 * same cursor. A new discovery or game invalidates every older token. */
static struct {
#ifndef GOLDEN_SURVEY
    /* The direct survey leaves all ordered lists with PR03. Its single
     * target slot word replaces this pointer in the reference link. */
    GameEntry *entries;
#endif
    uint32_t started;
    uint16_t size,total;
    Octet expected[SLOTS], seen[SLOTS];
    bool active, ready, resolving;
} game;

static void invalidate_game(void) {
    game.active=false;
#ifndef GOLDEN_SURVEY
    game.entries=NULL;
#endif
}

void board_game_end(GameScan scan) {
    if (scan==game_token) invalidate_game();
}

static bool game_clock(uint32_t *now) {
    return board_slrc610_ready() && enabled && !writer &&
           state.phase==PLAY && io.current && current_owner(now);
}

GameScan board_game_open(void) {
    invalidate_game();
    if (game_token==UINT32_MAX || !game_clock(&game.started)) return 0;
    game.active=true;
#ifndef GOLDEN_SURVEY
    game.ready=game.resolving=false;
    game.size=game.total=0;
    memset(game.seen,0,SLOTS);
#endif
    return ++game_token;
}

static bool fresh_game(GameScan scan) {
    uint32_t now=0;
    if (!game.active || scan!=game_token) return false;
    if (game_clock(&now) && now-game.started<350u) return true;
    invalidate_game();
    return false;
}

/* Convert ISO 15693 wire order or the ILT-M display order into a game
 * record. The tag keeps its own physical serial. Never used for originals. */
static bool replacement_identity(uint16_t printed,const Octet *uid,unsigned length,Octet out[8]) {
    if (length==8 && uid[7]==0xe0) {
        for (unsigned i=0;i<6;++i) out[i+2]=uid[5-i];
    } else if (length==6) memcpy(out+2,uid,6);
    else return false;
    put16(out,printed);
    return true;
}

bool board_game_resolve(GameScan scan,const Field *f,Octet out[8]) {
    if (!fresh_game(scan)) return false;
    if (!game.ready && f && out && f->kind!=ORIGINAL &&
        (f->uid_length==8 || f->uid_length==6) && valid_octets(f->uid,f->uid_length)) {
        game.resolving=true;
        /* Charge time since the start of discovery, including prior cards. */
        timed=true;
        radio_start=game.started;
        uint16_t id=read_sticker(f);
        if (id && fresh_game(scan) && replacement_identity(id,f->uid,f->uid_length,out))
            return true;
    }
    if (scan==game_token) invalidate_game();
    return false;
}

bool board_game_discover_v(GameScan scan, Octet record[GAME_DETAIL_BYTES]) {
    if (!fresh_game(scan)) return false;
#ifndef GOLDEN_SURVEY
    if (game.ready) goto reject;
#endif
    if (!(caps & CAP_V4) || !record || !valid_octets(record,2)) goto reject;
    timed=true;
    radio_start=game.started;
    Octet first[10], response[10], id[8];
    if (!poll_v(first) || !fresh_game(scan)) goto reject;
    uint16_t capacity=geometry_v(first);
    if (!capacity) goto reject;
    const Octet *uid=first+2;
#ifndef GOLDEN_SURVEY
    game.resolving=true;
#endif
    if (!fresh_game(scan) || !read_mapped(uid,capacity,state.work)) goto reject;
    uint16_t printed=golden_mapped_id(state.work);
    if (!enabled || !printed || !known_id(printed) || !fresh_game(scan) ||
        !replacement_identity(printed,uid,8,id) ||
        !poll_v(response) || !golden_equal(first,response,10) ||
        !release_frames() || !fresh_game(scan)) goto reject;
    memcpy(record+2,id,8);
    return true;
reject:
    release_frames();
    board_game_end(scan);
    return false;
}

#ifndef GOLDEN_SURVEY
bool board_game_expect(GameScan scan, GameEntry *entries, unsigned capacity,
                       const Octet expected[SLOTS]) {
    if (!fresh_game(scan)) return false;
    if (!expected || game.ready || game.resolving) goto reject;
    for (unsigned s=0;s<SLOTS;++s) {
        /* Bit seven denotes a native error, not a count. */
        if (expected[s]>=128) goto reject;
        game.total+=expected[s];
    }
    if (game.total>capacity || (game.total && !entries)) goto reject;
    memcpy(game.expected,expected,SLOTS);
    game.entries=entries;
    game.ready=true;
    return true;
reject:
    invalidate_game();
    return false;
}

bool board_game_add(GameScan scan, Octet slot, const Field *f, uint16_t original_id) {
    if (!fresh_game(scan)) return false;
    if (!game.ready || slot>=SLOTS || game.seen[slot]>=game.expected[slot] ||
        !f || !f->uid_length || f->uid_length>8 || !valid_octets(f->uid,f->uid_length) ||
        (f->kind==ORIGINAL)!=(original_id!=0)) goto reject;
    for (unsigned i=0;i<game.size;++i) {
        const GameEntry *p=&game.entries[i];
        if (p->uid_length==f->uid_length && golden_equal(p->uid,f->uid,f->uid_length)) goto reject;
    }
    /* Discovery and all reads share one budget, including antenna changes. */
    timed=true;
    radio_start=game.started;
    uint16_t id=original_id ? original_id : read_sticker(f);
    if (!id || !fresh_game(scan)) goto reject;
    GameEntry *p=&game.entries[game.size++];
    *p=(GameEntry){.uid_length=f->uid_length,.slot=slot,.printed=id,.original=f->kind==ORIGINAL};
    memcpy(p->uid,f->uid,f->uid_length);
    ++game.seen[slot];
    return true;
reject:
    invalidate_game();
    return false;
}

static bool complete_game(GameScan scan) {
    Octet counts[SLOTS]={0};
    if (!fresh_game(scan) || !game.ready || game.size!=game.total) return false;
    for (unsigned i=0;i<game.size;++i) {
        const GameEntry *p=&game.entries[i];
        if (p->slot>=SLOTS || !p->printed || !p->uid_length || p->uid_length>8 ||
            counts[p->slot]>=game.expected[p->slot]) {
            invalidate_game();
            return false;
        }
        ++counts[p->slot];
    }
    return true;
}

bool board_game_summary(GameScan scan, Octet *out, unsigned capacity) {
    if (!out || capacity<GAME_SUMMARY_BYTES || !complete_game(scan)) return false;
    Octet body[GAME_SUMMARY_BYTES]={0};
    for (unsigned i=0;i<game.size;++i) {
        const GameEntry *p=&game.entries[i];
        unsigned wire=SLOTS-1u-p->slot;
        ++body[wire];
        Octet *id=body+SLOTS+2*wire;
        put16(id,(uint16_t)(u16(id)^p->printed));
    }
    memcpy(out,body,GAME_SUMMARY_BYTES);
    return true;
}

bool board_game_stack(GameScan scan, Octet slot, Octet *out,
                      unsigned capacity, unsigned *length) {
    if (!out || !length || slot>=SLOTS || !complete_game(scan)) return false;
    unsigned bytes=2u*game.expected[slot];
    if (capacity<bytes) return false;
    for (unsigned i=0;i<game.size;++i) {
        const GameEntry *p=&game.entries[i];
        if (p->slot==slot) { put16(out,p->printed); out+=2; }
    }
    *length=bytes;
    return true;
}

/* The game uses a 16-bit card number and 48 bits of physical identity.
 * A replacement carries its own serial, independently of original cards.
 * Normalize ISO 15693's least-significant-byte-first wire order. ILT-M
 * supplies six serial octets in display order. No data is written to RF. */
static bool game_identity(const GameEntry *p, const GameIdentity *item, Octet id[8]) {
    if (p->uid_length!=item->uid_length || !golden_equal(p->uid,item->uid,p->uid_length) ||
        !valid_octets(item->prefix,2) || !valid_octets(item->original_id,8)) return false;
    if (p->original) {
        if (u16(item->original_id)!=p->printed) return false;
        memcpy(id,item->original_id,8);
    } else {
        for (unsigned i=0;i<8;++i) if (item->original_id[i]) return false;
        return replacement_identity(p->printed,p->uid,p->uid_length,id);
    }
    return true;
}

bool board_game_details(GameScan scan, Octet slot, const GameIdentity *native,
                        unsigned count, Octet *out, unsigned capacity, unsigned *length) {
    if (slot>=SLOTS || !out || !length || !complete_game(scan) ||
        count!=game.expected[slot] || (count && !native) ||
        capacity<count*GAME_DETAIL_BYTES) return false;
    /* Reject collisions before publishing a byte. Native records and the
     * scan buffer are immutable for the duration of this synchronous call. */
    unsigned index=0;
    for (unsigned i=0;i<game.size;++i) {
        const GameEntry *p=&game.entries[i];
        if (p->slot!=slot) continue;
        Octet id[8];
        if (!game_identity(p,&native[index++],id)) return false;
        unsigned prev=0;
        for (unsigned j=0;j<i;++j) {
            const GameEntry *q=&game.entries[j];
            if (q->slot!=slot) continue;
            Octet other[8];
            if (!game_identity(q,&native[prev++],other) || golden_equal(id,other,8)) return false;
        }
    }
    if (!fresh_game(scan)) return false;
    index=0;
    for (unsigned i=0;i<game.size;++i) {
        const GameEntry *p=&game.entries[i];
        if (p->slot!=slot) continue;
        memcpy(out,native[index].prefix,2);
        game_identity(p,&native[index++],out+2);
        out+=GAME_DETAIL_BYTES;
    }
    *length=count*GAME_DETAIL_BYTES;
    return true;
}

#endif

static bool start(const BoardIO *platform, bool restricted) {
    if (initialized || updating || reader_fault || !platform ||
        (!restricted && (!ALLOW_TYPE_A || !platform->known))) return false;
#ifdef GOLDEN_RESIDENT
    if (!restricted) return false;
#else
    slrc610=restricted;
#endif
    io=*platform;
    /* A mapped build can only offer four-byte Type 5 blocks. Never
     * derive write permission from the read bit alone. */
#ifdef GOLDEN_SURVEY
    /* One fixed binding and the built-in catalog only. An absent
     * permission provider leaves this profile read-only. */
    if (!io.exchange_v || !io.current || !io.light || !io.exclusive || io.known ||
        io.capabilities!=(CAP_V4|WRITE_V4)) return false;
    caps=io.approve_v ? CAP_V4|WRITE_V4 : CAP_V4;
#else
    if (GOLDEN_MAPPED_ONLY) {
        if (io.exchange_v && (io.capabilities & CAP_V4)) {
            caps=CAP_V4;
            if (io.inventory && io.light && io.exclusive && io.current)
                caps|=io.capabilities & WRITE_V4;
        }
    } else {
        if (io.exchange_v) caps|=io.capabilities & (CAP_V|CAP_COMPACT_V|CAP_V4);
        if (io.iltm_read) caps|=io.capabilities & CAP_ILTM;
        if (io.read_ndef) caps|=io.capabilities & (restricted ? CAP_TYPE5 : CAP_TYPE2|CAP_CLASSIC|CAP_TYPE5);
        if (io.inventory && io.light && io.exclusive && io.current) {
            /* Every write requires the paired read bit and an explicit write
             * capability. The original two profiles use a two-bit displacement. */
            uint16_t allow=(uint16_t)(((caps & (CAP_V|CAP_TYPE2))<<2) |
                ((caps & (CAP_CLASSIC|CAP_TYPE5|CAP_COMPACT_V|CAP_ILTM|CAP_V4))<<1));
            if (!io.iltm_write) allow&=~WRITE_ILTM;
            if (!io.write_ndef) allow&=~(WRITE_TYPE2|WRITE_TYPE5|WRITE_CLASSIC);
            caps|=io.capabilities & allow;
        }
    }
#endif
    initialized=true;
    return true;
}

bool board_init(const BoardIO *platform) { return start(platform,false); }

bool board_init_slrc610(const BoardIO *platform) {
    if (!start(platform,true)) return false;
    if (!GOLDEN_MAPPED_ONLY) caps &= CAP_V|WRITE_V|CAP_TYPE5|WRITE_TYPE5|CAP_COMPACT_V|WRITE_COMPACT_V|CAP_ILTM|WRITE_ILTM|CAP_V4|WRITE_V4;
    return true;
}

bool board_reader_blocked(void) { return updating || reader_fault; }

bool board_slrc610_ready(void) {
    return initialized && slrc610 && !board_reader_blocked() && !services_offline;
}

void board_slrc610_services(bool ready, uint32_t now) {
    if (!initialized || !slrc610) return;
    services_offline=!ready;
    if (!ready) board_disconnected(now);
}

bool board_begin_play(uint32_t now, bool owner_connected, bool updater_ready) {
    if (!initialized || board_reader_blocked() || services_offline) return false;
    if (!owner_connected || !updater_ready) {
        board_disconnected(now);
        return false;
    }
    if (state.phase!=PLAY) return false;
    invalidate_game();
    if (!enabled) clear_report(now);
    enabled=true;
    writer=false;
    return true;
}

bool board_enable_nfc(uint32_t now, bool owner_connected, bool updater_ready) {
    if (!board_begin_play(now,owner_connected,updater_ready)) return false;
    writer=true;
    return true;
}

void board_prepare_update(uint32_t now) {
    if (updating) return;
    updating=true;
    board_disconnected(now);
}

void board_reader_fault(uint32_t now) {
    reader_fault=true;
    board_disconnected(now);
}

bool board_nfc_stopped(void) { return stopped; }

/* Nine bytes. Version, command, increasing session number, 16-bit value, option.
 * No command starts a physical write. Only the local button can do that.
 * A GATT request already has a live game peer. Only that path can switch
 * from the game into the writer and resume the previous owner afterwards. */
static bool apply_command(const Octet *p, unsigned size, uint32_t now, const BoardPeer *gatt) {
#ifdef GOLDEN_SURVEY
    /* The direct controller accepts commands solely from the bound peer. */
    if (!gatt) return false;
#endif
    if (!p || size!=COMMAND_BYTES || !valid_octets(p,size) || p[0]!=1) return false;
    uint32_t session=(uint32_t)u16(p+2)<<16 | u16(p+4);
    uint16_t value=u16(p+6);
    if (p[1]==BEGIN_WRITE) {
        bool restore=enabled;
#ifdef GOLDEN_RESIDENT
#ifdef GOLDEN_SURVEY
        if (!has_report || scan_expired(now) ||
            (native_target && native_target!=p[8]+1u)) return false;
#endif
        if (golden_pr03_contended()) return false;
#endif
        if (suppress_button || !session || p[8]>=SLOTS ||
            !(caps & (WRITE_V|WRITE_TYPE2|WRITE_CLASSIC|WRITE_TYPE5|WRITE_COMPACT_V|WRITE_ILTM|WRITE_V4)))
            return false;
        if (gatt) {
            if (gatt_active || writer || state.phase!=PLAY || session!=state.session+1u)
                return false;
        } else if (session<=state.session) return false;
        /* A lookup callback can disconnect or revoke the owner. */
        if (!known_id(value) || (gatt && (!board_writer_live(gatt) ||
            !board_enable_nfc(now,true,true)))) return false;
        if (!enabled || !golden_begin(&state,session,value,p[8],now)) return false;
        clear_report(now);
        io.exclusive(true);
        if (gatt && enabled) {
            gatt_active=true;
            resume_play=restore;
        }
        return enabled;
    }
    if ((gatt && !gatt_active) || session!=state.session || state.phase==PLAY) return false;
    /* A pending heartbeat can cross the terminal indication. Let the
     * client read the result without extending or reopening the session. */
    if (state.phase==RESULT)
        return gatt && (p[1]==KEEP_ALIVE || p[1]==EXIT_WRITE) && !value && !p[8];
    if (!enabled || !writer) return false;
    if (p[1]==PREVIEW_SEEN) {
        if (state.phase!=REVIEW || value!=state.previous || p[8]!=(state.blank ? 1 : 2))
            return false;
        golden_contact(&state,session,now,true);
        return state.phase==READY;
    }
    if (value || p[8]) return false;
    if (p[1]==EXIT_WRITE) { golden_cancel(&state,now); return true; }
    if (p[1]!=KEEP_ALIVE) return false;
    golden_contact(&state,session,now,false);
    return state.phase!=RESULT;
}

bool board_command(const Octet *p, unsigned size, uint32_t now, bool owner_connected) {
    return owner_connected && enabled && writer && apply_command(p,size,now,NULL);
}

void board_disconnected(uint32_t now) {
    invalidate_game();
    enabled=writer=false;
    gatt_active=resume_play=owner_bound=false;
    clear_report(now);
    if (initialized) golden_cancel(&state,now);
}

bool board_writer_active(void) {
    return initialized && !updating && state.phase!=PLAY;
}

bool board_game_button(bool down) {
#ifdef GOLDEN_RESIDENT
    /* Suppress a queued edge after a failed startup diagnostic. A later
     * reader fault must still release normal play when the session ends. */
    if (!initialized && reader_fault) return true;
#endif
    if (initialized && !stopped && state.phase!=PLAY) return true;
    bool consumed=suppress_button;
    if (!down) suppress_button=false;
    return consumed;
}

void board_timer_failed(uint32_t now) {
    board_reader_fault(now);
    if (initialized && !updating && state.phase!=PLAY) {
        /* A missed timer cannot drive the delayed result. Preserve the
         * cancellation and never deliver a held press to normal play. */
        state.phase=PLAY;
        suppress_button=true;
        io.exclusive(false);
    }
}

bool board_tick(uint32_t now, bool owner_connected, bool button_down) {
    if (updating) {
        if (!stopped && state.phase!=PLAY) io.exclusive(false);
        stopped=true;
        return false;
    }
    if (!initialized) return false;
    if (!owner_connected && enabled) board_disconnected(now);
    if (state.phase==PLAY) return board_game_button(button_down);
    timed=false;
    golden_tick(&state,&radio,now,owner_connected,button_down);
    if (!release_frames() && state.phase==RESULT && state.result==VERIFIED)
        state.result=UNVERIFIED;
    if (updating) return false;
    if (state.phase==PLAY) {
        suppress_button=button_down;
        clear_report(now);
        if (gatt_active) {
            enabled=enabled && resume_play;
            gatt_active=resume_play=writer=false;
        }
        io.exclusive(false);
        return true;
    }
    /* A latched transport fault can leave the shared peripheral busy.
     * Keep the result timer and logical release, but never submit a cue. */
    if (reader_fault) return true;
    if (state.phase==RESULT && now-state.ended>UINT32_MAX/2) now=state.ended;
    Cue cue=golden_light(&state,now);
    io.light(state.slot,cue, (Octet)(cue.level/2));
    return true;
}

void board_status(Octet out[STATUS_BYTES]) {
    memset(out,0,STATUS_BYTES);
    if (!initialized) return;
    out[0]=1;
    uint16_t available=enabled ? caps : 0;
    if (!writer) available &= CAP_V|CAP_CLASSIC|CAP_TYPE2|CAP_TYPE5|CAP_COMPACT_V|CAP_ILTM|CAP_V4;
    out[1]=(Octet)(available & 255u);
    out[15]=(Octet)(available>>8);
    put16(out+2,(uint16_t)(state.session>>16));
    put16(out+4,(uint16_t)state.session);
    out[6]=(Octet)state.phase;
    out[7]=(Octet)state.result;
    out[8]=state.phase==PLAY ? 0xff : state.slot;
    out[9]=(Octet)state.profile;
    put16(out+10,state.card);
    put16(out+12,state.previous);
    out[14]=(Octet)((state.blank ? 1 : 0) | (state.touched ? 2 : 0));
}

uint32_t board_writer_bind(uint16_t game_owner,uint32_t now) {
    if (!board_slrc610_ready()) return 0;
    if (owner_bound || gatt_active) board_disconnected(now);
    if (owner_generation==UINT32_MAX) return 0;
    gatt_owner=game_owner;
    owner_bound=true;
    return ++owner_generation;
}

void board_owner_lost(const BoardPeer *p, uint16_t cid, uint32_t now) {
    if (p && owner_bound && cid==gatt_owner && p->game_owner==gatt_owner &&
        p->generation==owner_generation) board_disconnected(now);
}

bool board_writer_live(const BoardPeer *p) {
    return board_slrc610_ready() && p &&
           p->owner_connected && p->updater_ready && p->connection==p->game_owner &&
           owner_bound && p->connection==gatt_owner && p->generation==owner_generation;
}

bool board_writer_read(const BoardPeer *p, unsigned offset, Octet out[STATUS_BYTES]) {
    if (!out || offset || !board_writer_live(p)) return false;
    /* A read only offers capabilities. It never enables the radio. */
    if (!gatt_active && (state.phase!=PLAY || suppress_button || writer)) return false;
    board_status(out);
    if (!gatt_active) {
        out[1]=(Octet)(caps & 255u);
        out[15]=(Octet)(caps>>8);
    }
    return true;
}

bool board_writer_write(const BoardPeer *p, unsigned offset, bool write_request,
                        const Octet *data, unsigned length, uint32_t now) {
    return !offset && write_request && board_writer_live(p) && apply_command(data,length,now,p);
}
