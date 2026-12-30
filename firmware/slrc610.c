/* NXP SLRC610 Rev 5.1, sections 8.4.2, 8.10.3.6, 9.2 and 9.4–9.12.
 * The default path requires an already configured reader. Only the explicit
 * window binding can request another protocol. The direct application
 * selects a writer slot under a platform lease. No EEPROM writes. */
#ifdef GOLDEN_PR03_DIRECT
#include "pr03_start.h"
#else
#include "slrc610.h"
#endif
#include <limits.h>
#include <string.h>

enum {
    CMD=0x00, FIFO_CTRL=0x02, FIFO_LEN=0x04, FIFO_DATA=0x05, IRQ0=0x06, IRQ1=0x07,
    ERR=0x0a, STATUS=0x0b, RX_BITS=0x0c, TIMER=0x0e, T0=0x0f, T4=0x23,
    TX_CRC=0x2c, RX_CRC=0x2d,
    TX_DATA=0x2e, FRAME=0x33, RX_CTRL=0x35,
    IDLE=0, TRANSCEIVE=7, IRQ_ERR=2, IRQ_RX=4, IRQ_TX=8, IRQ_IDLE=16,
    FIFO_FLUSH=16, FIFO_SETTINGS=0x84, FIFO_HI=3,
    /* Host bounds, independent of the native reader's hardware timers. */
    FRAME_MS=80, POLL_LIMIT=32767, MAX_REPLY=41
};
#ifdef GOLDEN_PR03_DIRECT
#define window golden_pr03_radio
extern void pr03_select(uint16_t slot);
extern void pr03_settle(uint16_t count);
#else
static SlrcBus bus;
static SlrcCommand native_command;
#endif
static bool active, fault;
#ifdef GOLDEN_SURVEY
enum { BETWEEN_SLOTS=2, CHECKING_TAG=3 };
static uint16_t reserved;
#else
static bool reserved;
#endif
typedef struct {
    const Octet *tx;
    unsigned length;
    uint32_t start;
    Octet fifo_settings, clear_mask;
    bool dirty;
#ifdef GOLDEN_SURVEY
    bool silent;
#endif
} Frame;

#ifdef GOLDEN_PR03_DIRECT
/* The PR03 adapter has one fixed bounded register port. A missing
 * completion can leave the peripheral busy. Do not attempt cleanup I/O. */
void golden_pr03_bus_lost(void) { if (active) fault=true; }
#define access_reg golden_pr03_register
#define selected golden_pr03_current
#else
bool slrc610_attach_command(bool (*ready)(uint32_t *, unsigned *, unsigned *),
                            SlrcCommand command) {
    if (bus.ready || !ready || !command) return false;
    bus.ready=ready;
    native_command=command;
    return true;
}

bool slrc610_attach(const SlrcBus *platform) {
    if (bus.ready || !platform || !platform->ready ||
        !!platform->spi==!!platform->reg) return false;
    bus=*platform;
    return true;
}

bool slrc610_faulted(void) { return fault; }
void slrc610_bus_lost(void) { if (active) fault=true; }

/* One byte per address, even on a word-addressed XAP target. */
static bool access_reg(Octet address, bool write, Octet *v) {
    if (fault) return false;
    bool ok;
    if (bus.spi) {
        Octet result=0;
        ok=bus.spi((Octet)((address<<1) | (write ? 0u : 1u)),write ? *v : 0,&result);
        if (!write) *v=result;
    } else ok=bus.reg(address,write,v);
#if UCHAR_MAX > 255
    if (!write && *v>255u) return false;
#endif
    return ok && !fault;
}

static bool selected(uint32_t *now) {
    /* Table 221 also matches the frame registers in table 219. Require
     * positive evidence for TX and RX protocol 00 (1/4, SSC, 26 kBd). */
    unsigned tx=UINT_MAX,rx=UINT_MAX;
    return bus.ready(now,&tx,&rx) && tx==0 && rx==0;
}
#endif
static bool live(const Frame *f) {
    uint32_t now;
    return selected(&now) && board_frame_live(f->tx,f->length,now) &&
           now-f->start<FRAME_MS;
}
static bool read_reg(const Frame *f,Octet addr,Octet *value) {
    *value=0;
    return live(f) && access_reg(addr,false,value);
}
static bool matches(const Frame *f, Octet addr, Octet mask, Octet bits) {
    Octet value;
    return read_reg(f,addr,&value) && (value & mask)==bits;
}
static bool send_reg(Frame *f,Octet addr,Octet value) {
    if (!live(f)) return false;
    f->dirty=true; /* The bus might have applied a write before reporting failure. */
    return access_reg(addr,true,&value);
}

/* Only the read-only, unmasked one-slot inventory is unaddressed.
 * Restrict all operations to the controller's exact frame layouts. */
static unsigned reply_length(const Octet *tx,unsigned n) {
    if (!tx || n<3 || n>15) return 0;
#if UCHAR_MAX > 255
    for (unsigned i=0;i<n;i++) if (tx[i]>255u) return 0;
#endif
    if (n==3) return tx[0]==0x26 && tx[1]==1 && !tx[2] ? 10 : 0;
    if (n<10) return 0;
    if (n>10 && (tx[1]==0xab || tx[1]==0xb8)) {
        if (tx[0]!=0x22 || tx[2]!=4 || tx[9]!=4 || tx[10]!=0xe0) return 0;
        if (tx[1]==0xab) return n==11 && golden_slix2(tx+3) ? 8 : 0;
        if (n!=13 || tx[8]!=2 || !(tx[7]&16)) return 0;
        /* Compact blocks 0-2 or mapped blocks 1-12 only. */
        if (!GOLDEN_MAPPED_ONLY && !tx[11] && tx[12]==2) return 4;
        return tx[11]==1 && tx[12]==11 ? 13 : 0;
    }
    if (tx[9]!=0xe0 || !tx[8] || tx[8]==255) return 0;
    if (n==10) {
        if (tx[0]!=0x22) return 0;
#ifdef GOLDEN_SURVEY
        if (tx[8]==4 && (tx[1]==2 || tx[1]==0x26)) return 1;
#endif
        return tx[1]==0x2b ? 15 : 0;
    }
    if (tx[10]>=IMAGE_BYTES/4) return 0;
    if (tx[1]==0x20 && tx[0]==0x62 && n==11 && tx[10]<=12) return 6;
    if (tx[1]==0x21 && tx[0]==0x22 && n==15 && (!GOLDEN_MAPPED_ONLY || tx[10])) return 1;
#ifdef GOLDEN_SURVEY
    if (tx[1]==0x23 && tx[0]==0x62 && n==12 && tx[11]==5 &&
        (tx[10]==1 || tx[10]==7) && tx[8]==4 && tx[7]==1) return 31;
#else
    if (tx[1]==0x23 && tx[0]==0x62 && n==12 && tx[11]<8 && tx[10]+tx[11]<IMAGE_BYTES/4)
        return 1u+5u*(tx[11]+1u);
#endif
    return 0;
}

#ifndef GOLDEN_PR03_DIRECT
/* Offer only the current frame to the native driver. The application
 * serializes all events, including update and disconnect notification.
 * A missing or repeated permission check invalidates the reply. */
static const Frame *staged;
static bool granted;
static bool can_send(void) {
    const Frame *f=staged;
    staged=NULL;
    granted=f && !fault && live(f) && !fault;
    return granted;
}

unsigned slrc610_command(const Octet *tx,unsigned length,Octet *rx,unsigned capacity) {
    if (!native_command || active || fault || !rx) return 0;
    unsigned expected=reply_length(tx,length);
    if (!expected || expected>capacity || expected>MAX_REPLY) return 0;
    Frame f={.tx=tx,.length=length};
    Octet reply[MAX_REPLY];
    active=true;
    unsigned n=0;
    if (selected(&f.start) && board_frame_live(tx,length,f.start) && !fault) {
        /* A driver that reports the expected length without a status must
         * never inherit success from the previous frame. On XAP, missing
         * payload elements also remain outside the protocol octet range. */
        memset(reply,-1,expected);
        staged=&f;
        granted=false;
        n=native_command(tx,length,reply,expected,can_send);
        staged=NULL;
        if (!granted || fault || n!=expected || reply[0] || !live(&f) || fault) n=0;
        if (n) memcpy(rx,reply,n);
    }
    if (fault) board_reader_fault(f.start);
    active=false;
    return n;
}

#endif

#ifdef GOLDEN_PR03_DIRECT
/* SLRC610 Rev 5.1 tables 201 and 208. Low byte is the stock
 * EPC 4/848 preset, high byte is ISO 15693 1/4 SSC at 26 kBd.
 * No writable antenna values or private calibration data here. */
static const uint16_t preset[]={
    0x0080,0,0x83c5,0x0400,0x4005,0x0068,0x0041,0x0001,
    0x00a1,0x8400,0x0200,0x008e,0x3700,0,0,0,
    0x0008,0x1d0b,0,0x0101,0x0004,0x240c,0x6080,0xf0f0
};
#endif

/* Preserve the order and masks of frame-level checks. All entries
 * go through read_reg so each register still checks the live lease
 * and deadline. A register index and its mask share one XAP word. */
typedef struct { uint16_t reg_mask; Octet expected; } RegCheck;
#define REG_CHECK(reg,mask,bits) { ((reg)<<8)|(mask), (bits) }
static bool check_regs(const Frame *f,const RegCheck *list,unsigned count) {
    for (; count; --count,++list) {
        if (!matches(f,(Octet)(list->reg_mask>>8),(Octet)(list->reg_mask&255u),
                     list->expected)) return false;
    }
    return true;
}
#define CHECK_REGS(f,list) check_regs((f),(list),sizeof(list)/sizeof((list)[0]))

/* Each word holds a register address and a low-byte mask. Keep the same
 * order in both paths. For a frame, check timing and ownership on each
 * read and verify the six protocol settings just after IRQ0. Protocol
 * changes instead use port() with window ownership. Require stopped
 * timers with no TX auto-start, and never acknowledge IRQ1. */
static bool port(Octet reg,bool write,Octet *value);
static const uint16_t idle_checks[]={
    (CMD<<8)|255, (STATUS<<8)|7, (FIFO_CTRL<<8)|FIFO_HI,
    (FIFO_LEN<<8)|255, (IRQ0<<8)|0x1f,
    (IRQ1<<8)|0x3f, (TIMER<<8)|0xf0, (T4<<8)|0x80,
    (T0<<8)|0x30, ((T0+5)<<8)|0x30, ((T0+10)<<8)|0x30, ((T0+15)<<8)|0x30
};
static bool idle_reader(Frame *f) {
    for (unsigned i=0;i<sizeof idle_checks/sizeof idle_checks[0];++i) {
        Octet reg=(Octet)(idle_checks[i]>>8);
        Octet v=0;
        if (!(f ? read_reg(f,reg,&v) : port(reg,false,&v)) || (v & (idle_checks[i] & 255u))) return false;
        if (f && reg==FIFO_CTRL) f->fifo_settings=v & FIFO_SETTINGS;
        if (f && reg==IRQ0) {
            f->clear_mask=(Octet)(0x7f & ~v);
            static const RegCheck protocol[]={
                REG_CHECK(TX_CRC,0x7f,0x7b), REG_CHECK(RX_CRC,255,0x7b),
                REG_CHECK(TX_DATA,15,8), REG_CHECK(FRAME,0xcf,0x0f),
                REG_CHECK(RX_CTRL,0xcf,2), REG_CHECK(RX_BITS,0x70,0)
            };
            if (!CHECK_REGS(f,protocol)) return false;
        }
    }
    return true;
}

/* No new RF command during cleanup. Stop a possibly unfinished exchange,
 * flush our FIFO, and clear only IRQ0 bits that were absent on entry.
 * Failure here must not cause a retry or block the independent updater. */
static bool cleanup(const Frame *f) {
    Octet idle=IDLE,flush=(Octet)(f->fifo_settings|FIFO_FLUSH),mask=f->clear_mask;
    /* Check the remaining registers without borrowing a new frame. */
    static const uint16_t tail[]={
        (FIFO_LEN<<8)|255, (IRQ0<<8)|0x1f, (TIMER<<8)|0xf0, (T4<<8)|0x80, (IRQ1<<8)|0x3f
    };
    Octet value=0, status=0;
    if (!access_reg(CMD,true,&idle) ||
        !access_reg(CMD,false,&value) || value!=IDLE ||
        !access_reg(STATUS,false,&status) || (status & 7) ||
#ifdef GOLDEN_SURVEY
        /* Close the race between the last listen and Idle. Do not
         * turn a late start of frame or bytes into a silent result. */
        (f->silent && (!access_reg(IRQ0,false,&value) || (value&31)!=IRQ_TX ||
                       !access_reg(ERR,false,&value) || value ||
                       !access_reg(FIFO_LEN,false,&value) || value)) ||
#endif
        !access_reg(FIFO_CTRL,true,&flush) || !access_reg(IRQ0,true,&mask) ||
        !access_reg(FIFO_CTRL,false,&value) ||
        (value & (FIFO_HI|FIFO_SETTINGS))!=f->fifo_settings) return false;
    for (unsigned i=0;i<sizeof tail/sizeof tail[0];++i) {
        value=0;
        if (!access_reg((Octet)(tail[i]>>8),false,&value) || (value & (tail[i] & 255u))) return false;
    }
    return true;
}

static bool transfer(Frame *f,Octet *reply,unsigned expected) {
    if (!idle_reader(f)) return false;
#ifdef GOLDEN_PR03_DIRECT
    /* Verify TX and RX in the selected field before staging any bytes. */
    for (unsigned i=0;i<sizeof preset/sizeof preset[0];++i) {
        if (i==1) continue; /* 49h is reserved. */
        if (!matches(f,(Octet)(0x48+i),255,(Octet)(preset[i]>>8))) return false;
    }
#endif
    for (unsigned i=0;i<f->length;i++)
        if (!send_reg(f,FIFO_DATA,f->tx[i])) return false;
    /* A short or stale FIFO must never be transmitted. */
    if (!matches(f,FIFO_CTRL,FIFO_HI,0) ||
        !matches(f,FIFO_LEN,255,(Octet)f->length) ||
        !matches(f,IRQ0,0x1f,0) || !matches(f,CMD,255,IDLE) ||
        !send_reg(f,CMD,TRANSCEIVE)) return false;
#ifdef GOLDEN_SURVEY
    bool listening=false, receiving=false;
    uint32_t since=0;
#endif
    for (unsigned poll=0;poll<POLL_LIMIT;poll++) {
        Octet irq;
        if (!read_reg(f,IRQ0,&irq) || (irq & IRQ_ERR)) return false;
#ifdef GOLDEN_SURVEY
        /* NXP SLRC610 tables 57, 65 and 67. Bound a clean listening
         * interval separately from the ordinary failed-exchange timeout.
         * TxIRQ alone does not prove that the receiver is ready. */
        /* A preamble may arrive while polling. Wait for the completed
         * frame, but never let that exchange fall back to silence. */
        if (irq&(IRQ_RX|1)) receiving=true;
        if ((f->length==3 || f->tx[1]==2) && !receiving && (irq&31)==IRQ_TX) {
            Octet status;
            uint32_t now;
            if (!read_reg(f,STATUS,&status) || !selected(&now)) return false;
            if ((status&7)==6) {
                if (!listening) { since=now; listening=true; }
                if (now-since>=8u) {
                    static const RegCheck silence[]={
                        REG_CHECK(CMD,255,TRANSCEIVE), REG_CHECK(ERR,255,0),
                        REG_CHECK(FIFO_CTRL,FIFO_HI,0), REG_CHECK(FIFO_LEN,255,0),
                        REG_CHECK(IRQ0,31,IRQ_TX)
                    };
                    f->silent=CHECK_REGS(f,silence);
                    return false;
                }
            } else if ((status&7)==7) receiving=true;
            else if (listening) return false;
        } else if (listening && !(irq&IRQ_TX)) return false;
#endif
        if (!(irq & IRQ_IDLE)) continue;
        static const RegCheck received[]={
            REG_CHECK(ERR,255,0), REG_CHECK(RX_BITS,0x77,0), REG_CHECK(FIFO_CTRL,FIFO_HI,0)
        };
        if ((irq & (IRQ_RX|IRQ_TX))!=(IRQ_RX|IRQ_TX) ||
            !CHECK_REGS(f,received) || !matches(f,FIFO_LEN,255,(Octet)expected)) return false;
        for (unsigned i=0;i<expected;i++)
            if (!read_reg(f,FIFO_DATA,reply+i)) return false;
        static const RegCheck drained[]={
            REG_CHECK(FIFO_LEN,255,0), REG_CHECK(ERR,255,0), REG_CHECK(IRQ0,IRQ_ERR,0)
        };
        return !reply[0] && CHECK_REGS(f,drained);
    }
    return false;
}

#ifdef GOLDEN_PR03_DIRECT
static unsigned direct_exchange(const Octet *tx,unsigned length,Octet *rx,unsigned capacity) {
    /* Only golden_pr03_window calls this, with the lease held. */
#else
unsigned slrc610_exchange(const Octet *tx,unsigned length,Octet *rx,unsigned capacity) {
    if (!bus.ready || native_command || active || fault || !rx) return 0;
#endif
    unsigned expected=reply_length(tx,length);
    if (!expected || expected>capacity || expected>MAX_REPLY) return 0;
    Frame f={.tx=tx,.length=length};
    Octet reply[MAX_REPLY];
    active=true;
    bool ok=selected(&f.start) && board_frame_live(tx,length,f.start) &&
            transfer(&f,reply,expected);
    if (f.dirty && !fault && !cleanup(&f)) fault=true;
    if (fault) board_reader_fault(f.start);
#ifdef GOLDEN_SURVEY
    if (f.silent && !fault && live(&f)) {
        /* Keep this antenna energized across Quiet, the second
         * inventory and Ready. A field break would wake the target. */
        if (length==10) reserved=CHECKING_TAG;
        else if (reserved!=CHECKING_TAG) reserved=BETWEEN_SLOTS;
        active=false;
        return GOLDEN_V_SILENT;
    }
#endif
    if (ok && !fault && live(&f)) memcpy(rx,reply,expected);
    else expected=0;
    active=false;
    return expected;
}

/* Ordinary protocol selection uses the reader's preset command. The
 * native board owns all antenna-dependent values and the IRQ handoff. */
enum { LOAD_PROTOCOL=13, MODE3=7, TYPE5=0, ANTENNA=0x28, MODEM=0x48, LAST=0x5f };
static bool changed;
enum { ANTENNA_WORDS=18, RADIO_WORDS=ANTENNA_WORDS+LAST-MODEM+1 };
#ifdef GOLDEN_PR03_DIRECT
/* PR03 has one known modem preset. Only antenna values can vary. */
static Octet previous[ANTENNA_WORDS];
#else
static Octet previous[RADIO_WORDS];
static SlrcMode window;
bool slrc610_attach_mode(const SlrcMode *mode) {
    if (!bus.ready || native_command || window.owns || !mode || !mode->owns ||
        !mode->configure || !mode->release || active || fault) return false;
    window=*mode;
    return true;
}

#endif

static bool port(Octet reg,bool write,Octet *v) {
    if (fault || !window.owns() || !access_reg(reg,write,v)) {
        fault=true;
        return false;
    }
    return true;
}

static bool put(Octet reg,Octet value) {
    return port(reg,true,&value);
}

static bool check(Octet reg,Octet mask,Octet expected) {
    Octet value=0;
    return port(reg,false,&value) && (value & mask)==expected;
}

static bool quiet(void) { return idle_reader(NULL); }

/* Antenna configuration and protocol registers are distinct. The hole
 * at 49h is reserved. Never read, copy or write that register. */
static bool reader_settings(bool verify) {
    for (unsigned i=0;i<RADIO_WORDS;++i) {
        if (i==19) continue;
        Octet reg=(Octet)(i<ANTENNA_WORDS ? ANTENNA+i : MODEM+i-ANTENNA_WORDS);
        Octet value=0;
        if (!port(reg,false,&value)) return false;
#ifdef GOLDEN_PR03_DIRECT
        /* Reject an unknown native modem before changing the reader or
         * returning it to the game. Restoration remains inside the lease
         * even if the frame itself timed out or its owner disconnected. */
        if (i>=ANTENNA_WORDS) {
            if (value!=(preset[i-ANTENNA_WORDS]&255u)) { fault=true; return false; }
            continue;
        }
#endif
        if (verify) {
            if (previous[i]!=value) return false;
        } else previous[i]=value;
    }
    return true;
}

static bool load_mode(Octet mode) {
    if (!quiet() || !put(FIFO_DATA,mode) || !put(FIFO_DATA,mode) ||
        !check(FIFO_LEN,255,2) || !put(CMD,LOAD_PROTOCOL)) return false;
    for (unsigned n=0;n<1024;++n) {
        Octet irq=0;
        if (!port(IRQ0,false,&irq) || (irq & IRQ_ERR)) return false;
        if (!(irq & IRQ_IDLE)) continue;
        /* Table 65. MinFrameErr, CollDet, ProtErr and IntegErr can
         * outlive a rejected receive until the next receive. Check
         * every command/FIFO error here and all bits in transfer(). */
        return check(CMD,255,IDLE) && check(ERR,0xe8,0) && check(FIFO_LEN,255,0) &&
               put(IRQ0,IRQ_IDLE) && quiet();
    }
    return false;
}

static bool restore_mode(void) {
    active=true;
    bool restored=!fault && window.owns();
    if (changed && restored) {
        restored=load_mode(MODE3) && window.owns() &&
                 window.configure(MODE3,previous) && quiet() && reader_settings(true);
    }
#ifdef GOLDEN_PR03_DIRECT
    /* Off on entry means the writer selected a slot. Clear the PIOs
     * even on a failed bus, but never use another owner's lines. */
    if (changed && !(previous[0]&8)) {
        if (window.owns()) pr03_select(0xffffu);
        else restored=false;
    }
#endif
    if (!restored || fault) fault=true;
    reserved=changed=false;
    window.release(!fault);
    active=false;
    return !fault;
}

#ifdef GOLDEN_PR03_DIRECT
unsigned golden_pr03_window(const Octet *tx,unsigned length,Octet *rx,unsigned capacity) {
#else
unsigned slrc610_window(const Octet *tx,unsigned length,Octet *rx,unsigned capacity) {
#endif
    if (!window.owns || active || fault || !rx) return 0;
    unsigned expected=reply_length(tx,length);
    if (!expected || expected>capacity) return 0;
    if (!reserved) {
        uint32_t now=0;
        active=true;
#ifdef GOLDEN_PR03_DIRECT
        bool ok=golden_pr03_current(&now);
#else
        unsigned transmit=UINT_MAX,receive=UINT_MAX;
        bool ok=bus.ready(&now,&transmit,&receive) && transmit==MODE3 && receive==MODE3;
#endif
        ok=ok && board_frame_live(tx,length,now) && window.owns() && board_frame_cleanup(restore_mode);
        if (ok) {
            reserved=true;
            ok=quiet() && reader_settings(false);
#ifdef GOLDEN_PR03_DIRECT
            /* Native game owns an active antenna. Writer inventory must
             * surrender a quiet field with TxEn off under the same lease. */
            if (ok) {
                unsigned slot=board_frame_slot();
                bool writing=slot<SLOTS;
#ifdef GOLDEN_SURVEY
                if (previous[0]!=(writing ? PR03_DRIVE_OFF : PR03_DRIVE_ON) || !window.owns()) fault=true;
#else
                if (writing==((previous[0]&8)!=0) || !window.owns()) fault=true;
#endif
                ok=!fault && golden_pr03_current(&now) && board_frame_live(tx,length,now);
                if (ok && writing) pr03_select(slot);
            }
#else
            ok=ok && (previous[0] & 8);
#endif
            if (ok) {
                changed=true;
#ifdef GOLDEN_SURVEY
                const Octet *native=previous;
#else
                const Octet *native=NULL;
#endif
                ok=load_mode(TYPE5) && window.owns() && window.configure(TYPE5,native) &&
                   check(ANTENNA,8,8);
#ifdef GOLDEN_PR03_DIRECT
                /* The existing game field already received this delay.
                 * For the writer, configure enables TxEn as its last step. */
                if (ok && !(previous[0]&8)) pr03_settle(1500);
#endif
            }
        }
        active=false;
        if (!ok || fault) return 0;
    }
#ifdef GOLDEN_SURVEY
    else if (reserved==BETWEEN_SLOTS) {
        /* Reuse only a quiescent, previously configured NFC-V modem.
         * Never change the native game's antenna. All five antennas
         * must use the same validated board profile. */
        uint32_t now;
        unsigned slot=board_frame_slot();
        const Octet on=PR03_DRIVE_ON, off=PR03_DRIVE_OFF;
        if (length!=3 || slot>=SLOTS || (previous[0]&8) || !quiet() ||
            !golden_pr03_current(&now) || !board_frame_live(tx,length,now)) return 0;
        active=true;
        bool ok=false;
        if (check(ANTENNA,255,on) && put(ANTENNA,off) && check(ANTENNA,255,off) && window.owns()) {
            pr03_select(0xffffu);
            pr03_select(slot);
            ok=golden_pr03_current(&now) && board_frame_live(tx,length,now) &&
               put(ANTENNA,on) && check(ANTENNA,255,on);
            if (ok) pr03_settle(1500);
        }
        active=false;
        if (!ok || fault) return 0;
        reserved=true;
    }
#endif
    if (!window.owns()) { fault=true; return 0; }
#ifdef GOLDEN_PR03_DIRECT
    return direct_exchange(tx,length,rx,capacity);
#else
    return slrc610_exchange(tx,length,rx,capacity);
#endif
}
