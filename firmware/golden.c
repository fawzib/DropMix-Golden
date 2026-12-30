#include "golden.h"
#include <string.h>

/* Exactly the NDEF message emitted by Sticker.image. CRC32 detects interrupted
 * writes only. This format makes no claim of manufacturer authenticity. */
static const Octet mime[] = "application/vnd.dropmix.golden";
enum { NDEF_LEN = 3 + sizeof mime - 1 + COMPACT_BYTES };

/* The A05 reference ROM does not export the C library memcmp symbol.
 * All protocol comparisons here require only exact element equality. */
bool golden_equal(const Octet *a, const Octet *b, unsigned count) {
    for (unsigned i=0; i<count; ++i) if (a[i]!=b[i]) return false;
    return true;
}

static void payload(Octet p[COMPACT_BYTES], uint16_t id) {
    memcpy(p, "DMXG", 4);
    p[4] = 1;
    p[5] = 0;
    p[6] = (Octet)(id >> 8);
    p[7] = (Octet)(id & 255u);
    uint32_t crc = UINT32_MAX;
    for (int i=0; i<8; i++) {
        crc ^= p[i];
        for (int bit=0; bit<8; bit++)
            crc = (crc >> 1) ^ ((crc & 1u) ? UINT32_C(0xedb88320) : 0u);
    }
    crc = ~crc;
    for (int i=0; i<4; i++) p[i+8] = (Octet)((crc >> (24-i*8)) & 255u);
}

uint16_t golden_read_compact(const Octet bytes[COMPACT_BYTES]) {
    Octet expected[COMPACT_BYTES];
    if (!bytes) return 0;
    uint16_t id=(uint16_t)((uint16_t)bytes[6]<<8 | bytes[7]);
    payload(expected,id);
    return golden_equal(bytes,expected,COMPACT_BYTES) ? id : 0;
}

static void message(Octet *out, uint16_t id) {
    out[0]=0xd2;
    out[1]=sizeof mime-1;
    out[2]=COMPACT_BYTES;
    memcpy(out+3,mime,sizeof mime-1);
    payload(out+NDEF_LEN-COMPACT_BYTES,id);
}

/* Fill exactly the 48-byte TLV area. A mapped writer keeps the four
 * original capability bytes. Only the raw format creates a container. */
static void fill_body(Octet out[MAPPED_BYTES], uint16_t id) {
    out[4]=3;
    out[5]=NDEF_LEN;
    message(out+6,id);
    out[6+NDEF_LEN]=0xfe;
}

/* All supported target formats fit in the prefix. Raw SLIX2 writes also
 * clear the remaining blocks and verification checks every one of them. */
static bool target_matches(const Golden *g, const Image data) {
    if (!golden_equal(data,g->target,MAPPED_BYTES)) return false;
    for (unsigned i=MAPPED_BYTES;i<IMAGE_BYTES;++i) if (data[i]) return false;
    return true;
}

static const Octet *target_block(const Golden *g, unsigned block) {
    /* In the mapped build all addressed blocks fit in the target. */
    static const Octet zeros[4]={0};
    return GOLDEN_MAPPED_ONLY || block<MAPPED_BYTES/4 ? g->target+4*block : zeros;
}

uint16_t golden_read(const Image data) {
    if (GOLDEN_MAPPED_ONLY) return 0; /* No full raw SLIX2 image. */
    if (!data || data[0]!=0xe1 || data[1]!=0x40 || data[2]!=39 || data[3]>1 ||
        data[4]!=3 || data[5]!=NDEF_LEN || data[6+NDEF_LEN]!=0xfe) return 0;
    for (unsigned i=7+NDEF_LEN;i<IMAGE_BYTES;i++) if (data[i]) return 0;
    return golden_read_ndef(data+6,NDEF_LEN);
}

uint16_t golden_read_ndef(const Octet *data, uint16_t count) {
    if (!data || count!=NDEF_LEN || data[0]!=0xd2 || data[1]!=sizeof mime-1 ||
        data[2]!=COMPACT_BYTES || !golden_equal(data+3,mime,sizeof mime-1)) return 0;
    return golden_read_compact(data+NDEF_LEN-COMPACT_BYTES);
}

/* Only a complete Golden TLV identifies a previous card. No prior
 * length is used as a memory offset. */
uint16_t golden_mapped_id(const Octet p[MAPPED_BYTES]) {
#ifdef GOLDEN_SURVEY
    /* Compare every TLV octet using the same encoder as the writer. */
    Octet expected[MAPPED_BYTES];
    const Octet *body=p+MAPPED_BYTES-1-COMPACT_BYTES;
    uint16_t id=(uint16_t)((uint16_t)body[6]<<8 | body[7]);
    fill_body(expected,id);
    return golden_equal(p+4,expected+4,MAPPED_BYTES-4) ? id : 0;
#else
    if (p[4]!=3 || p[MAPPED_BYTES-1]!=0xfe) return 0;
    return golden_read_ndef(p+6,p[5]);
#endif
}

bool golden_slix2(const Octet uid[8]) {
    return uid && uid[7]==0xe0 && uid[6]==4 && uid[5]==1 && (uid[4]&0x18)==8;
}

/* Keep disabled profiles constant at their call sites. The A05 size
 * build otherwise retains the bodies behind calls that always return
 * false, including unsupported write operations. */
#if GOLDEN_MAPPED_ONLY
#define message_profile(p) ((void)(p), false)
#define compact_profile(p) ((void)(p), false)
#else
static bool message_profile(Presence p) {
#ifdef GOLDEN_SLRC610_ONLY
    return p==ONE_TYPE5;
#else
    return p==ONE_TYPE2 || p==ONE_CLASSIC || p==ONE_TYPE5;
#endif
}

static bool compact_profile(Presence p) {
    return p==ONE_COMPACT_V || p==ONE_ILTM;
}
#endif

/* For SDK NDEF, use an internal length-prefixed snapshot. Only the message
 * portion is handed to the NDEF writer. Reject truncated or ambiguous reads. */
static bool snapshot(const Golden *g, const Reader *r, Image bytes) {
    if (GOLDEN_MAPPED_ONLY)
        return g->profile==ONE_MAPPED_V4 && r->read && r->write4 && r->read(g->uid,bytes);
    if (compact_profile(g->profile)) {
        memset(bytes,0,IMAGE_BYTES);
        return r->read_compact && r->write_compact && r->read_compact(g->profile,g->uid,bytes);
    }
    if (g->profile==ONE_SLIX2)
        return golden_slix2(g->uid) && r->read && r->write4 && r->read(g->uid,bytes);
    if (g->profile==ONE_MAPPED_V4)
        return r->read && r->write4 && r->read(g->uid,bytes);
    if (!message_profile(g->profile) || !r->read_ndef || !r->write_ndef) return false;
    uint16_t n=UINT16_MAX;
    memset(bytes,0,IMAGE_BYTES);
    if (!r->read_ndef(g->profile,g->uid,bytes+2,IMAGE_BYTES-2,&n) || n>IMAGE_BYTES-2) return false;
    bytes[0]=(Octet)(n>>8);
    bytes[1]=(Octet)(n & 255u);
    return true;
}

static const Octet empty_tlv[] = { 3, 0, 0xfe, 0 };

static bool inspect(Golden *g, const Reader *r) {
    Octet *p = g->before;
    if (!snapshot(g,r,p)) return false;
    if (GOLDEN_MAPPED_ONLY || g->profile==ONE_MAPPED_V4) {
        /* Treat existing contents as opaque. A valid Golden message can
         * supply a preview, but neither its length nor its absence grants
         * permission. Only the canonical empty container skips the prompt. */
#ifndef GOLDEN_SURVEY
        if (p[0]!=0xe1 || p[1]!=0x40 || p[2]<6 || p[3]>1) return false;
#endif
        g->previous=golden_mapped_id(p);
        /* golden_begin zeroed the entire target buffer. */
        memcpy(g->target+4,empty_tlv,4);
        g->blank=golden_equal(p+4,g->target+4,MAPPED_BYTES-4);
        memcpy(g->target,p,4);
        fill_body(g->target,g->card);
        return true;
    }
    if (compact_profile(g->profile)) {
        /* Never overwrite a Type 5 container using the compact format. */
        if (g->profile==ONE_COMPACT_V && (p[0]==0xe1 || p[0]==0xe2)) return false;
        g->blank=true;
        for (unsigned i=0;i<COMPACT_BYTES;i++) if (p[i]) g->blank=false;
        g->previous=golden_read_compact(p);
        payload(g->target,g->card);
        return true;
    }
    if (message_profile(g->profile)) {
        uint16_t n=(uint16_t)((uint16_t)p[0]<<8 | p[1]);
        g->blank=n==0;
        g->previous=golden_read_ndef(p+2,n);
        g->target[1]=NDEF_LEN;
        message(g->target+2,g->card);
        return true;
    }
    if (GOLDEN_MAPPED_ONLY) return false;
    bool formatted = p[0] == 0xe1;
    if (p[0] == 0xe2 || (formatted && (p[1]!=0x40 || p[2]!=39 || p[3]>1))) return false;
    unsigned i = formatted ? 4 : 0;
    if (formatted && p[4]==3 && p[5]==0) i+=2;
    if (formatted && p[i]==0xfe) i++;
    while (i<IMAGE_BYTES && !p[i]) i++;
    g->blank = i == IMAGE_BYTES;
    g->previous = golden_read(p);
    g->target[0]=0xe1;
    g->target[1]=0x40;
    g->target[2]=39;
    g->target[3]=formatted ? p[3] : 1;
    fill_body(g->target,g->card);
    return true;
}

bool golden_begin(Golden *g, uint32_t session, uint16_t card, Octet slot, uint32_t now) {
    if (g->phase!=PLAY || !session || session==g->session || !card || slot>=5) return false;
    /* Do not materialize a whole controller as a temporary on XAP. */
    memset(g,0,sizeof *g);
    g->phase=PLACE;
    g->session=session;
    g->card=card;
    g->slot=slot;
    g->began=g->contact=g->pressed=now;
    g->down=true;
    return true;
}

static void end(Golden *g, Result result, uint32_t now) {
    g->phase = result==VERIFIED ? RESULT : COPY_FAILED;
    g->result = result;
    g->ended = now;
    g->fresh = false;
}

void golden_cancel(Golden *g, uint32_t now) {
    if (g->phase!=PLAY && g->phase!=RESULT) {
        end(g, g->touched ? UNVERIFIED : CANCELED, now);
        g->phase=RESULT;
    }
}

/* No active attempt remains in COPY_FAILED. Only the owner can keep
 * the idle session alive. A disconnect or lost heartbeat always exits. */
bool golden_expired(const Golden *g, uint32_t now) {
    return now-g->contact>=3000u || (g->phase!=COPY_FAILED && now-g->began>=45000u);
}

void golden_contact(Golden *g, uint32_t session, uint32_t now, bool preview_shown) {
    if (session!=g->session || g->phase==PLAY || g->phase==RESULT) return;
    if (golden_expired(g,now)) { golden_cancel(g, now); return; }
    g->contact = now;
    if (preview_shown && g->phase==REVIEW) {
        g->released=false;  // Sample the idle button after the preview is visible.
        g->phase=READY;
    }
}

/* Never trust the tick's timestamp across blocking radio operations. */
static bool fresh(Golden *g, const Reader *r, uint32_t *now) {
    if (g->phase==RESULT) return false;
    bool connected=r && r->current && r->current(now);
    if (g->phase==RESULT) return false;
    if (!connected || golden_expired(g,*now)) {
        golden_cancel(g,*now);
        return false;
    }
    return true;
}

/* Verify the preserved capability container, empty length and expected
 * body on both sides of the staged write. Always take a fresh reading. */
static bool staged_matches(const Golden *g, const Reader *r, Image check,
                           const Octet *expected, unsigned size) {
    return r->read(g->uid,check) && golden_equal(check,expected,4) &&
        golden_equal(check+4,empty_tlv,4) && golden_equal(check+8,expected+8,size-8);
}

/* On Type 5 invalidate the length, update changed blocks, then publish.
 * The selected SDK driver owns the full NDEF transaction. */
static void write_next(Golden *g, const Reader *r, uint32_t now, Image check) {
    if (compact_profile(g->profile)) {
        /* Invalidate the first unit, fill the remainder, publish the marker
         * last. One addressed unit per tick, with fresh inventory each time. */
        static const Octet invalid[4]={0};
        unsigned width=g->profile==ONE_ILTM ? 2u : 4u;
        bool publish=g->block==COMPACT_BYTES/width;
        if (g->block==1) {
            bool cleared=r->read_compact(g->profile,g->uid,check) &&
                golden_equal(check,invalid,width) &&
                golden_equal(check+width,g->before+width,COMPACT_BYTES-width);
            if (!fresh(g,r,&now)) return;
            if (!cleared) { end(g,UNVERIFIED,now); return; }
        }
        Octet unit=publish ? 0 : g->block;
        const Octet *data=g->touched ? g->target+unit*width : invalid;
        g->touched=true;
        bool ok=r->write_compact(g->profile,g->uid,unit,data);
        if (!fresh(g,r,&now)) return;
        if (!ok) end(g,UNVERIFIED,now);
        else if (publish) g->phase=VERIFY;
        else ++g->block;
        return;
    }
    if (message_profile(g->profile)) {
        g->touched=true;
        bool ok=r->write_ndef(g->profile,g->uid,g->target+2,NDEF_LEN);
        if (!fresh(g,r,&now)) return;
        if (ok) g->phase=VERIFY;
        else end(g,UNVERIFIED,now);
        return;
    }
    Octet block;
    const Octet *bytes;
    if (!g->touched) {
        block = 1;
        bytes = empty_tlv;
    } else {
        if (!g->block) {
            /* A successful radio acknowledgement alone is insufficient. */
            bool cleared=staged_matches(g,r,check,g->before,IMAGE_BYTES);
            if (!fresh(g,r,&now)) return;
            if (!cleared) { end(g,UNVERIFIED,now); return; }
        }
        unsigned limit=g->profile==ONE_MAPPED_V4 ? MAPPED_BYTES/4 : IMAGE_BYTES/4;
        while (g->block<limit && (g->block==1 ||
                golden_equal(g->before+g->block*4, target_block(g,g->block), 4))) g->block++;
        if ((GOLDEN_MAPPED_ONLY || g->profile==ONE_MAPPED_V4) && g->block==limit) {
            /* Do not publish a body that an earlier write only claimed to store. */
            bool ready=staged_matches(g,r,check,g->target,MAPPED_BYTES);
            if (!fresh(g,r,&now)) return;
            if (!ready) { end(g,UNVERIFIED,now); return; }
        }
        block = g->block==limit ? 1 : g->block++;
        bytes = target_block(g,block);
    }
    g->touched = true;
    bool ok=r->write4(g->uid,block,bytes);
    if (!fresh(g,r,&now)) return;
    if (!ok) end(g,UNVERIFIED,now);
    else if (block==1 && bytes!=empty_tlv) g->phase=VERIFY;
}

void golden_tick(Golden *g, const Reader *r, uint32_t now, bool connected, bool button) {
    if (g->phase==PLAY) return;
    if (g->phase==RESULT) {
        if (now-g->ended >= 1200u) {
            uint32_t session=g->session;
            Result result=g->result;
            memset(g,0,sizeof *g);
            g->session=session;
            g->result=result;
        }
        return;
    }
    if (!connected || golden_expired(g,now)) {
        golden_cancel(g, now);
        return;
    }

    // Confirmation is a release after a fresh, short press in READY. Holding
    // the same button to escape must never start a write.
    bool confirm=false;
    if (button && !g->down) {
        g->pressed=now;
        g->fresh=g->phase==READY && g->released;
    }
    if (button && now-g->pressed>=2000u) { golden_cancel(g, now); return; }
    if (!button && g->down) {
        uint32_t duration=now-g->pressed;
        if (duration>=2000u) { golden_cancel(g, now); return; }
        confirm=g->fresh && duration>=40u && duration<=750u;
        g->fresh=false;
    }
    g->down=button;
    if (g->phase==COPY_FAILED) return; /* No scan or automatic retry. */
#ifdef GOLDEN_SURVEY
    /* The next 20 ms timer starts only after this callback returns.
     * A full sweep here can miss a short press. Keep the reader idle
     * while awaiting the preview or button. A qualifying release still
     * requires a fresh survey and a byte-for-byte snapshot below. */
    if (g->phase==READY) {
        if (!button) g->released=true;
        if (!confirm) return;
    } else if (g->phase==REVIEW) return;
#else
    if (g->phase==READY && !button) g->released=true;
#endif
    Octet uid[8];
    Presence seen=r && r->scan ? r->scan(g->slot, uid) : UNSAFE;
    if (!fresh(g,r,&now)) return;
    if (g->phase==PLACE && seen==EMPTY) return;
    if ((GOLDEN_MAPPED_ONLY && seen!=ONE_MAPPED_V4) ||
        (seen!=ONE_SLIX2 && seen!=ONE_MAPPED_V4 && !message_profile(seen) && !compact_profile(seen)) ||
        (g->phase!=PLACE && (seen!=g->profile || !golden_equal(g->uid,uid,8)))) {
        end(g, g->touched ? UNVERIFIED : REJECTED, now);
        return;
    }
    if (g->phase==PLACE) {
        g->profile=seen;
        memcpy(g->uid,uid,8);
        bool ok=inspect(g,r);
        if (!fresh(g,r,&now)) return;
        if (!ok) end(g,REJECTED,now);
        else g->phase=REVIEW;
        return;
    }
    if (button) return;
    Octet *current=g->work;
#ifdef GOLDEN_SURVEY
    /* Only a confirmed release can reach this line in READY. */
    bool recheck=g->phase==READY;
#else
    bool recheck=g->phase==READY && confirm;
#endif
    if (recheck || (g->phase==WRITE && !g->touched)) {
        // The first write may be delayed after confirmation. Check the same
        // UID's contents again in the actual write tick, even if the UID matched.
        bool ok=snapshot(g,r,current);
        if (!fresh(g,r,&now)) return;
        if (!ok || !golden_equal(current,g->before,IMAGE_BYTES)) {
            end(g,REJECTED,now);
            return;
        }
        if (g->phase==READY) {
            g->phase=target_matches(g,current) ? VERIFY : WRITE;
            return;
        }
    }
    if (g->phase==WRITE) {
        write_next(g,r,now,current);
    } else if (g->phase==VERIFY) {
        bool ok=snapshot(g,r,current) && target_matches(g,current);
        if (fresh(g,r,&now)) end(g,ok ? VERIFIED : UNVERIFIED,now);
    }
}

/* Illuminate only the chosen slot. For the button ring, use the same cue at
 * half intensity, restoring normal game ownership in PLAY. */
Cue golden_light(const Golden *g, uint32_t now) {
    unsigned ms = (now-g->began)%1000u;
    /* 215/500 reduces to 43/100. The largest product is 21,500. */
    Octet pulse=(Octet)(40+(ms<500 ? ms : 1000-ms)*43u/100u);
    switch (g->phase) {
    case PLACE: return (Cue){GOLDEN_BLUE,pulse};
    case REVIEW: return (Cue){GOLDEN_VIOLET,pulse};
    case READY: return g->blank ? (Cue){GOLDEN_BLUE,255} : (Cue){GOLDEN_AMBER,pulse};
    case WRITE: return (Cue){GOLDEN_AMBER,255};
    case VERIFY: return (Cue){GOLDEN_VIOLET,(ms/150)%2 ? 60 : 255};
    case COPY_FAILED: return (Cue){GOLDEN_RED,pulse};
    case RESULT:
        ms=now-g->ended;
        if (ms<300 || (ms>=500 && ms<800))
            return (Cue){g->result==VERIFIED ? GOLDEN_GREEN : GOLDEN_RED,255};
        break;
    case PLAY: break;
    }
    return (Cue){GOLDEN_OFF,0};
}
