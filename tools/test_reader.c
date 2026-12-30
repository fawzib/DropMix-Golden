/* Exercise the actual SLRC610 register adapter with no radio or hardware.
 * Use a new executable instance for each irreversible updater transition. */
#include "../firmware/board.h"
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "reader_model.h"

static uint32_t now;
static uint16_t id;
static Octet image[USER_BYTES];
static unsigned frames, step;
static bool half_ms;
static Field tag={DEDICATED_V,{1,2,3,4,16,3,4,0xe0},32,false,8};
static bool timer(uint32_t *time) {
    *time=now;
    if (!half_ms || (hw.calls&1)) now+=step;
    return true;
}
static unsigned other_reads;
static bool sdk_read(Presence profile,const Octet uid[8],Octet *data,uint16_t cap,uint16_t *size) {
    assert(profile==ONE_TYPE5 && uid && cap>=45);
    ++other_reads;
    memcpy(data,image+6,45);
    *size=45;
    return true;
}
static unsigned iltm_read(const Octet serial[8],uint16_t words[6]) {
    assert(serial);
    ++other_reads;
    for (unsigned i=0;i<6;i++)
        words[i]=(uint16_t)(image[39+2*i]*256u+image[40+2*i]);
    return 6;
}
static unsigned air(const Octet *q,unsigned n,Octet *r,unsigned cap) {
    assert(n>=11 && q[0]==0x62 && !memcmp(q+2,tag.uid,8));
    unsigned count=q[1]==0x23 ? 1u+q[11] : 1u;
    assert(cap>=1+count*5 && q[10]+count<=79);
    assert(!slrc610_exchange(q,n,r,cap)); /* no nested frame */
    frames++;
    r[0]=0;
    for (unsigned i=0;i<count;i++) {
        unsigned offset=4*(q[10]+i);
        if (tag.kind==SLIX2) assert(q[1]==0x23 && n==12);
        else {
            assert(q[1]==0x20 && n==11 && offset<12);
            offset+=39;
        }
        r[1+i*5]=0;
        memcpy(r+2+i*5,image+offset,4);
    }
    return 1+count*5;
}
static void reset(void) {
    model_reset();
    frames=step=0;
    half_ms=false;
    now=1;
}
static void quiet(void) {
    assert(!hw.size && !hw.tx && !hw.cleanup && !hw.r[0]);
    assert(hw.r[2]==0x84 && hw.r[6]==0x20 && !slrc610_faulted());
}
static void unfit(Octet address,Octet value) {
    reset();
    hw.r[address]=value;
    assert(!board_game_card(&tag,0) && !frames && !hw.writes);
    assert(hw.r[address]==value && !slrc610_faulted());
}
static void handoff(unsigned stop) {
    reset();
    hw.stop_at=stop;
    assert(!board_game_card(&tag,0));
    assert(hw.shutdown && hw.transfers>=stop && !board_nfc_stopped());
    assert(hw.sent<=1);
    quiet();
    unsigned at=hw.transfers;
    assert(!board_tick(++now,true,false) && board_nfc_stopped());
    assert(!board_begin_play(++now,true,true) && !board_enable_nfc(now,true,true));
    assert(!board_game_card(&tag,0) && hw.transfers==at);
}
int main(int argc,char **argv) {
    assert(argc==2 || argc==3);
    FILE *file=fopen(argv[1],"rb");
    assert(file);
    int hi=fgetc(file),lo=fgetc(file);
    assert(hi>=0 && lo>=0);
    id=(uint16_t)(hi*256u+lo);
    assert(fread(image,1,sizeof image,file)==sizeof image);
    fclose(file);
    assert(golden_read(image)==id && board_catalog_id(id));

    BoardIO io={.capabilities=CAP_COMPACT_V|CAP_V|CAP_ILTM|CAP_TYPE5,
                .exchange_v=air,.current=timer,.read_ndef=sdk_read,.iltm_read=iltm_read};
    Field ndef={NDEF_TYPE5,{1,2,3,4,5,6,2,0xe0},45,false,8};
    Field iltm={ILTM_USER,{1,2,3,4,5,6},64,false,6};
    SlrcBus invalid={model_spi,model_reg,model_ready};
    assert(!slrc610_attach(NULL) && !slrc610_attach(&invalid));
    invalid.spi=NULL; invalid.reg=NULL;
    assert(!slrc610_attach(&invalid));
    model_install(&io,false);
    assert(board_init_slrc610(&io));
    assert(!board_game_card(&tag,0) && !hw.transfers);
    assert(board_begin_play(0,true,true));
    if (argc==3) {
        unsigned point;
        assert(sscanf(argv[2],"%u",&point)==1 && point>0);
        handoff(point);
        return 0;
    }
    Octet request[]={0x62,0x20,1,2,3,4,16,3,4,0xe0,0}, reply[6]={0x55};
    assert(!slrc610_exchange(request,sizeof request,reply,sizeof reply));
    assert(!hw.transfers && reply[0]==0x55);

    reset();
    assert(board_game_card(&tag,0)==id && frames==3 && hw.sent==3);
    quiet();
    /* All bytes of this frame use the same number of model bus operations. */
    unsigned accesses=hw.transfers/3, calls=hw.calls/3;
    assert(accesses*3==hw.transfers && calls*3==hw.calls);
    assert(accesses==59); /* Keep the separate updater process sweep exhaustive. */
    tag=(Field){SLIX2,{1,2,3,4,8,1,4,0xe0},316,false,8};
    reset();
    assert(board_game_card(&tag,0)==id && frames==10 && hw.sent==10);
    quiet();
    reset(); step=1; half_ms=true;
    /* Each frame fits the individual budget. The complete read must still
     * relinquish control when the aggregate budget expires. */
    assert(!board_game_card(&tag,0) && frames>=7 && frames<10 && now>=350 && now<=353);
    quiet();
    tag=(Field){DEDICATED_V,{1,2,3,4,16,3,4,0xe0},32,false,8};

    unfit(0,7); unfit(0,0x80); unfit(11,6); unfit(2,1); unfit(6,4);
    unfit(0x2c,0x7a); unfit(0x2d,0xfb); unfit(0x2e,3); unfit(0x33,0x05);
    unfit(0x35,0x42); unfit(0x35,3); unfit(12,0x10);
    unfit(7,1); unfit(7,0x20); unfit(14,0x10); unfit(0x23,0x80);
    for (unsigned t=0;t<4;t++) unfit((Octet)(0x0f+t*5),0x10);
    reset(); hw.tx_mode=2;
    assert(!board_game_card(&tag,0) && !hw.transfers);
    reset(); hw.rx_mode=2;
    assert(!board_game_card(&tag,0) && !hw.transfers);
    reset(); hw.size=1; hw.fifo[0]=0x7c;
    assert(!board_game_card(&tag,0) && hw.size==1 && hw.fifo[0]==0x7c && !hw.writes);
    reset(); hw.r[2]=0;
    assert(board_game_card(&tag,0)==id && !hw.r[2] && !hw.size);
    reset(); hw.delays=3; step=1; now=UINT32_MAX-20;
    assert(board_game_card(&tag,0)==id && now<1000);
    quiet();

    for (int fault=STALLED;fault<BAD_CLEAN;fault++) {
        reset(); hw.fault=(enum FaultMode)fault;
        assert(!board_game_card(&tag,0));
        quiet();
        assert(hw.sent==(unsigned)(fault!=SHORT_FIFO));
        if (fault==STALLED) assert(hw.transfers<33000 && !frames);
    }
    reset(); hw.fault=STALLED; step=1; now=UINT32_MAX-43;
    assert(!board_game_card(&tag,0) && hw.sent==1 && !frames && hw.transfers<100);
    quiet();
    /* Revoking the current window before/after any operation must suppress
     * the result and leave the reader ready for the next authorized window. */
    for (unsigned i=1;i<=calls;i++) {
        reset(); hw.revoke_at=i;
        assert(!board_game_card(&tag,0) && hw.revoked && hw.sent<=1);
        quiet();
    }
    /* All non-cleanup transfers can report a bus failure. The last eleven
     * operations are the independent cleanup and its readback. */
    for (unsigned i=1;i<=accesses-11;i++) {
        reset(); hw.fail_at=i;
        assert(!board_game_card(&tag,0) && hw.sent<=1);
        quiet();
    }
    reset();
    assert(board_game_card(&ndef,0)==id && board_game_card(&iltm,0)==id && other_reads==2);
    hw.fault=BAD_CLEAN;
    assert(!board_game_card(&tag,0) && slrc610_faulted());
    Octet status[STATUS_BYTES];
    board_status(status);
    assert(!status[1] && !status[15]);
    assert(!board_begin_play(now,true,true) && !board_enable_nfc(now,true,true));
    assert(!board_game_card(&ndef,0) && !board_game_card(&iltm,0) && other_reads==2);
    unsigned end=hw.transfers;
    assert(!board_game_card(&tag,0) && hw.transfers==end);
    board_prepare_update(now);
    assert(!board_tick(++now,true,false) && board_nfc_stopped() && hw.transfers==end);
    printf("SLRC610 register model: %u bus transfers, %u permission checks per frame. Faults, timeouts, cleanup and handoff passed.\n",
           accesses,calls);
    return 0;
}
