/* Host-only SLRC610 register or whole-command model. The supplied air
 * callback sees only transmissions released at the last permission check. */
#ifndef GOLDEN_READER_MODEL_H
#define GOLDEN_READER_MODEL_H
#include "../firmware/slrc610.h"
#include <assert.h>
#include <string.h>

typedef unsigned (*Air)(const Octet *, unsigned, Octet *, unsigned);
enum FaultMode {
    MODEL_OK, STALLED, BAD_ALIGN, CRC_ERROR, COLLISION, EXTRA_DATA, HIGH_LENGTH,
    TAG_ERROR, IRQ_ERROR, NO_RX, SHORT_FIFO, OVERRUN, NO_TX, LATE_ERROR, BAD_CLEAN
};
/* Synthetic ISO 15693 inventory and full system information. Only the
 * simulated tag owns this field. The application gets bytes over the bus. */
static inline unsigned model_info_v(const Field *tag,const Octet *q,unsigned n,
                                    Octet *r,unsigned cap) {
    assert(tag->uid_length==8 && tag->capacity>=4 && !(tag->capacity%4));
    memset(r,0,cap);
    if (q[1]==1) {
        assert(n==3 && q[0]==0x26 && !q[2] && cap==10);
        r[1]=0x31;
    } else {
        assert(q[1]==0x2b && n==10 && q[0]==0x22 && cap==15);
        assert(!memcmp(q+2,tag->uid,8));
        r[1]=15;
        r[10]=0x31;
        r[12]=(Octet)(tag->capacity/4-1);
        r[13]=3;
        r[14]=1;
    }
    memcpy(r+2,tag->uid,8);
    return cap;
}
static struct {
    Air air;
    bool (*clock)(uint32_t *now);
    Octet r[128], fifo[256];
    unsigned size, sent, transfers, calls, writes, stop_at, fail_at, revoke_at;
    unsigned progress, delays, late_at;
    unsigned tx_mode, rx_mode;
    bool stop_staged_write;
    bool shutdown, revoked, tx, cleanup;
    enum FaultMode fault;
} hw;

#ifdef GOLDEN_TEST_MODE
/* These settings are intentionally synthetic. The native application, not
 * this test, would supply antenna tuning and grant one exclusive slot. */
static struct {
    unsigned switches, releases, failed, interrupt, damage, error;
    bool isolated, lost;
    Octet original[128];
} modes;
static bool model_owns(void) { return !modes.lost && !modes.isolated; }
static void protocol_registers(unsigned mode) {
    /* SLRC610 Rev 5.1, tables 201 and 208. Keep the independent C
     * transport model on the same documented presets as the board. */
    static const Octet nfcv[24]={0,0,0x83,4,0x40,0,0,0,0,0x84,2,0,0x37,0,0,0,
                                 0,0x1d,0,1,0,0x24,0x60,0xf0};
    static const Octet epc[24]={0x80,0,0xc5,0,5,0x68,0x41,1,0xa1,0,0,0x8e,0,0,0,0,
                                8,0x0b,0,1,4,0x0c,0x80,0xf0};
    assert(mode==0 || mode==7);
    for (unsigned reg=0x48;reg<=0x5f;++reg)
        if (reg!=0x49) hw.r[reg]=(mode ? epc : nfcv)[reg-0x48];
}
static void model_mode3(void) {
    for (unsigned reg=0x28;reg<=0x39;++reg) hw.r[reg]=(Octet)(reg^0x89);
    /* The startup and pre-scan writes observed in PR03. Gaps remain
     * synthetic. No inference about analog values in another protocol. */
    hw.r[0x28]=0x8f; hw.r[0x29]=16; hw.r[0x2a]=1;
    hw.r[0x2c]=16; hw.r[0x2d]=0xfb; hw.r[0x2e]=14; hw.r[0x2f]=0;
    hw.r[0x32]=0x18; hw.r[0x33]=1; hw.r[0x36]=0x8e; hw.r[0x37]=0x36;
    protocol_registers(7);
    hw.tx_mode=hw.rx_mode=7;
    memcpy(modes.original,hw.r,sizeof hw.r);
}
static void switch_protocol(void) {
    assert(hw.size==2 && hw.fifo[0]==hw.fifo[1] && !hw.tx && model_owns());
    unsigned next=hw.fifo[0];
    assert(next==0 || next==7);
    ++modes.switches;
    hw.size=0;
    if (modes.interrupt==modes.switches) board_prepare_update(0);
    if (modes.failed==modes.switches) { hw.r[0]=13; return; }
    if (modes.error && modes.switches==2) hw.r[10]=(Octet)modes.error;
    protocol_registers(next);
    hw.r[6]|=0x10;
}
static bool model_configure(unsigned mode,const Octet *saved) {
    assert(model_owns() && !hw.tx && !hw.size && hw.r[0x48]==(mode ? 0x80 : 0));
    hw.tx_mode=hw.rx_mode=mode;
    if (!mode) {
        assert(!saved);
        hw.r[0x2c]=hw.r[0x2d]=0x7b;
        hw.r[0x2e]=8; hw.r[0x33]=15; hw.r[0x35]=2;
        if (modes.damage==1) return false;
        if (modes.damage==2) modes.lost=true;
        if (modes.damage==3) hw.rx_mode=7;
        if (modes.damage==15) hw.r[0x28]&=(Octet)~8u;
    } else {
        assert(mode==7 && saved && !memcmp(saved,modes.original+0x28,18));
        memcpy(hw.r+0x28,saved,18);
        if (modes.damage==4) return false;
        if (modes.damage>=0x28) hw.r[modes.damage]^=1;
    }
    return true;
}
static void model_release(bool restored) {
    ++modes.releases;
    if (!restored) { modes.isolated=true; return; }
    assert(model_owns() && hw.tx_mode==7 && hw.rx_mode==7);
    assert(!memcmp(hw.r+0x28,modes.original+0x28,18));
    assert(!memcmp(hw.r+0x48,modes.original+0x48,24));
    assert(hw.r[6]==modes.original[6] && hw.r[7]==modes.original[7]);
}
#endif

static bool model_ready(uint32_t *t,unsigned *tx_mode,unsigned *rx_mode) {
    *tx_mode=hw.tx_mode;
    *rx_mode=hw.rx_mode;
    if (++hw.calls==hw.revoke_at) hw.revoked=true;
    if (hw.stop_staged_write && !hw.shutdown && !hw.tx &&
        hw.size==15 && hw.fifo[1]==0x21) {
        hw.shutdown=true;
        board_prepare_update(0);
    }
    if (hw.revoked || !hw.clock(t)) return false;
    if (hw.late_at && hw.calls==hw.late_at) *t+=80;
    return true;
}
#ifndef GOLDEN_TEST_COMMAND
static void complete_frame(void) {
    assert(hw.tx && hw.size);
    Octet reply[64]={0};
    unsigned n=hw.size;
    const Octet *p=hw.fifo;
    unsigned cap=p[1]==1 ? 10 : p[1]==0x2b ? 15 :
                 p[1]==0x20 ? 6 : p[1]==0x21 ? 2 : p[1]==0x23 ? 41 :
                 p[1]==0xab ? 8 : p[1]==0xb8 && n==13 ? 2u+p[12] : 0;
    assert(cap<=sizeof reply);
    assert(cap);
    hw.size=hw.air(p,n,reply,cap);
    assert(hw.size<=cap);
    memcpy(hw.fifo,reply,hw.size);
    hw.r[0]=0;
    hw.r[11]=0;
    hw.r[6]|=0x1c; /* Tx, Rx, Idle */
    hw.tx=false;
    switch (hw.fault) {
    case BAD_ALIGN: hw.r[12]=3; break;
    case CRC_ERROR: hw.r[10]=1; break;
    case COLLISION: hw.r[10]=4; break;
    case EXTRA_DATA: hw.size++; break;
    case HIGH_LENGTH: hw.r[2]|=1; break;
    case TAG_ERROR: hw.fifo[0]=1; break;
    case IRQ_ERROR: hw.r[6]|=2; break;
    case NO_RX: hw.r[6]&=(Octet)~4u; break;
    case NO_TX: hw.r[6]&=(Octet)~8u; break;
    case OVERRUN: hw.r[10]=0x20; break;
    default: break;
    }
}

static bool model_reg(Octet addr,bool writing,Octet *v) {
    assert(addr<128);
    ++hw.transfers;
    if (hw.transfers==hw.fail_at) return false;
    if (hw.transfers==hw.stop_at) {
        hw.shutdown=true;
        board_prepare_update(0);
    }
    if (writing) {
        ++hw.writes;
        switch (addr) {
        case 0:
#ifdef GOLDEN_TEST_MODE
            if (*v==13) { switch_protocol(); break; }
            if (*v==7) assert(hw.tx_mode==0 && hw.rx_mode==0 && model_owns());
#endif
            if (*v==0) {
                hw.cleanup=true;
                if (hw.fault==BAD_CLEAN) return false;
                hw.r[0]=0;
                hw.r[11]=0;
                hw.tx=false;
            } else {
                assert(*v==7 && hw.size && hw.size<=15 && !hw.r[0] && !hw.revoked);
                assert(!hw.shutdown || hw.stop_at==hw.transfers);
                hw.r[0]=7;
                hw.r[10]&=0xe8; /* Receive flags clear on the next receive. */
                hw.r[11]=3;
                hw.progress=0;
                hw.tx=true;
                hw.sent++;
            }
            break;
        case 2:
            assert(hw.cleanup && *v==(0x10 | (hw.r[2]&0x84)));
            hw.size=0;
            hw.r[2]&=0x84;
            break;
        case 5:
            assert(!hw.tx && hw.size<15 && !hw.revoked);
            hw.fifo[hw.size++]=*v;
            break;
        case 6:
#ifdef GOLDEN_TEST_MODE
            if (!hw.cleanup && *v==0x10) {
                assert(hw.r[6]&0x10);
                hw.r[6]&=(Octet)~0x10;
                break;
            }
#endif
            assert(hw.cleanup && !(*v & 0x80));
            hw.r[6]&=(Octet)~*v;
            hw.cleanup=false;
            break;
        default: assert(0); /* No other register writable in this model. */
        }
    } else if (addr==4) {
        *v=(Octet)hw.size;
        if (hw.fault==SHORT_FIFO && !hw.sent && hw.size) --*v;
    } else if (addr==5) {
        assert(hw.size && !hw.tx);
        *v=hw.fifo[0];
        --hw.size;
        memmove(hw.fifo,hw.fifo+1,hw.size);
        if (hw.fault==LATE_ERROR && !hw.size) hw.r[10]=1;
    } else {
        if (addr==6 && hw.tx && hw.fault!=STALLED && ++hw.progress>hw.delays)
            complete_frame();
        *v=hw.r[addr];
    }
    return true;
}

static bool model_spi(Octet addr,Octet data,Octet *response) {
    if (addr&1) {
        assert(!data);
        return model_reg(addr>>1,false,response);
    }
    return model_reg(addr>>1,true,&data);
}
static void model_reset(void) {
    Air air=hw.air;
    bool (*clock)(uint32_t *)=hw.clock;
    memset(&hw,0,sizeof hw);
    hw.air=air;
    hw.clock=clock;
    hw.r[2]=0x84; /* Verify both persistent FIFOControl bits survive. */
    hw.r[6]=0x20; /* Preexisting native low-water alarm. */
    hw.r[0x2c]=0x7b; hw.r[0x2d]=0x7b; hw.r[0x2e]=8;
    hw.r[0x33]=15; hw.r[0x35]=2;
#ifdef GOLDEN_TEST_MODE
    model_mode3();
#endif
}
#ifdef GOLDEN_TEST_PACKED
#include "../firmware/csr_reader.h"
static bool submitted, busy_port;
static unsigned wait_for, polls, starts, replies;
static uint16_t reply_word;
static unsigned char observed[256][256];
#ifdef GOLDEN_TEST_TRACE
static FILE *cycle;
#endif
static bool submit_packed(uint16_t word) {
    assert(!submitted);
    ++starts;
    if (busy_port) return false;
    Octet address=(Octet)(word&255u),data=(Octet)(word>>8);
    if (address&1) assert(data==255);
    if (!model_reg(address>>1,!(address&1),&data)) return false;
    observed[address][data]=1;
#ifdef GOLDEN_TEST_TRACE
    if (cycle) {
        assert(fputc(address,cycle)!=EOF);
        assert(fputc(data,cycle)!=EOF);
    }
#endif
    reply_word=(uint16_t)(((address&1) ? data : 0x69u)*256u+0x5a);
    submitted=true;
    return true;
}
static bool receive_packed(uint16_t *word) {
    assert(submitted);
    ++polls;
    if (wait_for) { --wait_for; return false; }
    *word=reply_word;
    submitted=false;
    ++replies;
    return true;
}
#ifdef GOLDEN_TEST_MAILBOX
static volatile uint16_t held, acknowledged, message, size_word, options, incoming;
static unsigned stall_at, bad_completion;
static bool start_word(void) {
    assert(!held && !acknowledged && size_word==2 && !options);
    held=1;
    if (!submit_packed(message)) return false;
    if (stall_at==starts || wait_for) return true;
    uint16_t result;
    assert(receive_packed(&result));
    incoming=result;
    acknowledged=bad_completion==1 ? 2 : 1;
    if (bad_completion==2) held=0;
    /* Poison staging fields after the simulated peripheral has consumed
     * them so that the next request must initialize them again. */
    size_word=options=0xffffu;
    return true;
}
static const GoldenReaderMailbox mailbox={
    &held,&acknowledged,&message,&size_word,&options,&incoming,start_word,model_ready
};
#endif
#endif
static void model_install(BoardIO *io,bool spi) {
    hw.air=io->exchange_v;
    hw.clock=io->current;
    model_reset();
#ifdef GOLDEN_TEST_PACKED
    (void)spi;
    (void)model_spi;
    GoldenReaderPort port={submit_packed,receive_packed,model_ready};
    assert(!golden_csr_reader_attach(NULL));
#ifdef GOLDEN_TEST_MAILBOX
    GoldenReaderMailbox invalid=mailbox;
    invalid.done=NULL;
    assert(!golden_csr_mailbox_attach(NULL) && !golden_csr_mailbox_attach(&invalid));
    assert(golden_csr_mailbox_attach(&mailbox) && !golden_csr_mailbox_attach(&mailbox));
#else
    assert(golden_csr_reader_attach(&port));
#endif
    assert(!golden_csr_reader_attach(&port) && !starts && !polls);
#else
    SlrcBus b={spi ? model_spi : NULL,spi ? NULL : model_reg,model_ready};
    assert(slrc610_attach(&b));
    assert(!slrc610_attach(&b));
#endif
#ifdef GOLDEN_TEST_MODE
    SlrcMode window={model_owns,model_configure,model_release};
    assert(!slrc610_attach_mode(NULL) && slrc610_attach_mode(&window));
    assert(!slrc610_attach_mode(&window));
    io->exchange_v=slrc610_window;
#else
    io->exchange_v=slrc610_exchange;
#endif
    assert(!hw.transfers);
}
#else
enum CommandFault { NORMAL_FRAME, NO_GRANT, DOUBLE_GRANT, UNCERTAIN_BUS, MISSING_STATUS, BAD_REPLY };
static enum CommandFault command_fault;
static bool (*last_grant)(void);
static unsigned model_command(const Octet *tx,unsigned n,Octet *reply,unsigned cap,
                              bool (*can_send)(void)) {
    assert(!hw.tx && n<=sizeof hw.fifo && cap && cap<=41);
    assert(!slrc610_command(tx,n,reply,cap));
    assert(!slrc610_exchange(tx,n,reply,cap));
    last_grant=can_send;
    hw.size=n;
    memcpy(hw.fifo,tx,n);
    if (command_fault!=MISSING_STATUS) memset(reply,0,cap);
    if (command_fault==UNCERTAIN_BUS) slrc610_bus_lost();
    bool granted=command_fault!=NO_GRANT && can_send();
    hw.size=0;
    if (command_fault==NO_GRANT) return cap;
    if (!granted) return 0;
    if (command_fault==DOUBLE_GRANT) {
        assert(!can_send());
        return cap;
    }
    if (command_fault==MISSING_STATUS) {
        /* A valid payload and a plausible length, but no status written. */
        assert(tx[1]==0x20 && cap==6);
        Octet valid[6];
        assert(hw.air(hw.fifo,n,valid,cap)==cap && !valid[0]);
        memcpy(reply+1,valid+1,cap-1);
        assert(reply[0]!=0);
        return cap;
    }
    if (command_fault==BAD_REPLY) {
        reply[0]=1;
        return cap;
    }
    hw.tx=true;
    ++hw.sent;
    unsigned count=hw.air(hw.fifo,n,reply,cap);
    hw.tx=false;
    return count;
}
static void model_install(BoardIO *io,bool spi) {
    (void)spi;
    hw.clock=io->current;
    hw.air=io->exchange_v;
    assert(!slrc610_attach_command(NULL,model_command));
    assert(!slrc610_attach_command(model_ready,NULL));
    assert(slrc610_attach_command(model_ready,model_command));
    assert(!slrc610_attach_command(model_ready,model_command));
    io->exchange_v=slrc610_command;
    assert(!hw.transfers && !hw.calls && !hw.sent);
}
#endif
#endif
