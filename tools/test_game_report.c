/* Java sticker images -> simulated ISO 15693 -> game summary and CTI lists.
 * The native reader supplies the order. All physical identities here are synthetic. */
#include "../firmware/board.h"
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "reader_model.h"

static uint32_t now;
static bool linked=true;
static unsigned delay, reads;
static Octet mem[USER_BYTES];
static Field sticker={MAPPED_V4,{1,2,3,4,5,6,2,0xe0},316,false,8};
static Field other={MAPPED_V4,{2,2,3,4,5,6,2,0xe0},316,false,8};
static Field original={ORIGINAL,{9,8,7,6,5,4,3,2},0,false,8};
static bool tick(uint32_t *out) { *out=now; return linked; }
static unsigned step,fail_step,change,affected;
static unsigned air(const Octet *q,unsigned n,Octet *r,unsigned cap) {
    ++step;
    if (fail_step==step) {
        if (!change) return 0;
        if (change==1) board_disconnected(now);
        if (change==2) now+=350;
        if (change==7) board_prepare_update(now);
    }
    if (q[1]==1 || q[1]==0x2b) {
        unsigned result=model_info_v(&sticker,q,n,r,cap);
        if (fail_step==step) {
            if (change==3) return result-1;
            if (change==4) r[affected]^=1;
            if (change==5) r[12]=11;
            if (change==6) r[8]=0;
        }
        return result;
    }
    assert(n==11 && q[0]==0x62 && q[1]==0x20 && cap==6 && q[10]<13);
    assert(!memcmp(q+2,sticker.uid,8) || !memcmp(q+2,other.uid,8) ||
           (!memcmp(q+2,sticker.uid,6) && q[8]==5 && q[9]==0xe0));
    r[0]=0; r[1]=1; /* locked tags are still playable */
    memcpy(r+2,mem+4*q[10],4);
    now+=delay;
    ++reads;
    return 6;
}

static GameEntry buffer[6];
static GameScan scan;
static Octet summary[GAME_SUMMARY_BYTES], list[12];
static unsigned length;
static GameIdentity native[2];
static Octet detail[2*GAME_DETAIL_BYTES];
static bool begin(const Octet counts[SLOTS]) {
    scan=board_game_open();
    return scan && board_game_expect(scan,buffer,6,counts);
}
static bool open_slot(unsigned s,unsigned count) {
    Octet counts[SLOTS]={0};
    counts[s]=(Octet)count;
    return begin(counts);
}
static void report(FILE *f,Octet slot,uint16_t a,uint16_t b) {
    unsigned count=(a!=0)+(b!=0);
    assert(board_game_summary(scan,summary,sizeof summary));
    unsigned wire=SLOTS-1u-slot;
    for (unsigned i=0;i<SLOTS;++i) {
        assert(summary[i]==(i==wire ? count : 0));
        unsigned id=256u*summary[SLOTS+i*2]+summary[SLOTS+i*2+1];
        assert(id==(i==wire ? a^b : 0));
    }
    memset(list,0,sizeof list);
    assert(board_game_stack(scan,slot,list,sizeof list,&length) && length==2*count);
    assert(list[0]*256u+list[1]==a && list[2]*256u+list[3]==b);
    memset(native,0,sizeof native);
    memset(detail,0,sizeof detail);
    for (unsigned i=0;i<count;++i) {
        const GameEntry *p=&buffer[i];
        native[i].uid_length=p->uid_length;
        memcpy(native[i].uid,p->uid,p->uid_length);
        native[i].prefix[0]=0xaa;
        native[i].prefix[1]=(Octet)i;
        if (p->original) {
            memcpy(native[i].original_id,list+i*2,2);
            memset(native[i].original_id+2,0xa9,6);
        }
    }
    assert(board_game_details(scan,slot,native,count,detail,sizeof detail,&length));
    assert(length==GAME_DETAIL_BYTES*count);
    for (unsigned i=0;i<count;++i) {
        const Octet *data=detail+i*GAME_DETAIL_BYTES;
        assert(!memcmp(data,native[i].prefix,2) && !memcmp(data+2,list+i*2,2));
        if (buffer[i].original) assert(!memcmp(data+2,native[i].original_id,8));
        else for (unsigned k=0;k<6;++k) assert(data[4+k]==buffer[i].uid[5-k]);
    }
    if (f) {
        assert(fwrite(summary,1,sizeof summary,f)==sizeof summary);
        assert(fwrite(list,1,4,f)==4);
        assert(fwrite(detail,1,sizeof detail,f)==sizeof detail);
    }
}

static void discover_refusal(unsigned at,unsigned fault,unsigned index) {
    Octet out[10],before[10];
    memset(out,0x67,sizeof out);
    memcpy(before,out,sizeof out);
    GameScan token=board_game_open();
    step=0;
    fail_step=at;
    change=fault;
    affected=index;
    assert(token);
    if (board_game_discover_v(token,out)) {
        fprintf(stderr,"Unexpected discovery at frame %u fault %u index %u\n",at,fault,index);
        assert(0);
    }
    unsigned sent=step;
    assert(sent>=at && !memcmp(before,out,10));
    assert(!board_game_discover_v(token,out) && step==sent && !memcmp(before,out,10));
    fail_step=0;
    assert(board_begin_play(++now,true,true));
}

static void discovery_limits(void) {
    /* Two inventory replies surround one system request and thirteen
     * addressed reads. Fail each frame without publishing a partial entry. */
    for (unsigned at=1;at<=16;++at)
        for (unsigned fault=0;fault<=2;++fault) discover_refusal(at,fault,0);
    const unsigned discovery_frames[]={1,2,16};
    for (unsigned i=0;i<3;++i) {
        unsigned at=discovery_frames[i];
        discover_refusal(at,3,0); /* short reply */
        discover_refusal(at,4,0); /* tag error */
        discover_refusal(at,4,1); /* DSFID or layout flags */
    }
    for (unsigned index=2;index<10;++index) {
        discover_refusal(2,4,index);
        discover_refusal(16,4,index);
    }
    discover_refusal(1,6,0); /* no manufacturer */
    discover_refusal(2,4,10); /* DSFID mismatch */
    discover_refusal(2,4,13); /* block size */
    discover_refusal(2,5,0); /* insufficient memory */
#ifndef GOLDEN_TEST_COMMAND
    hw.fault=COLLISION;
    discover_refusal(0,0,0);
    assert(step==1);
    model_reset();
    hw.fault=CRC_ERROR;
    discover_refusal(0,0,0);
    assert(step==1);
    model_reset();
#endif
    for (unsigned offset=0;offset<52;offset++) {
        Octet saved=mem[offset];
        /* A smaller in-bounds CC or switching MBREAD off can be legal. */
        mem[offset]=offset==2 ? 40 : offset==3 ? 16 : (Octet)(saved^1);
        discover_refusal(0,0,offset);
        mem[offset]=saved;
    }
    Octet output[10]={0x43,0x99};
    GameScan expired=board_game_open();
    now+=350;
    step=0;
    assert(!board_game_discover_v(expired,output) && !step);
    assert(board_game_discover_v(board_game_open(),output) && step==16);
    puts("Type 5 discovery rejected missing, stale, disconnected, changed and malformed inputs.");
}

static void limits(uint16_t id) {
    GameScan old;
    Octet invalid[SLOTS]={0,0,0,0,128};
    Octet resolved[8], empty[SLOTS]={0};
    memset(resolved,0x27,sizeof resolved);
    unsigned prev=reads;
    old=board_game_open();
    assert(old && !board_game_resolve(old,&original,resolved) && reads==prev);
    assert(!board_game_resolve(old,&sticker,resolved));
    assert(open_slot(1,1) && !board_game_resolve(scan,&sticker,resolved) && reads==prev);
    old=board_game_open();
    scan=board_game_open();
    assert(!board_game_resolve(old,&sticker,resolved) && reads==prev);
    now+=350;
    assert(!board_game_resolve(scan,&sticker,resolved) && reads==prev);
    delay=30;
    scan=board_game_open();
    assert(!board_game_resolve(scan,&sticker,resolved) && reads>prev);
    delay=0;
    for (unsigned k=0;k<8;++k) assert(resolved[k]==0x27);
    scan=board_game_open();
    assert(board_game_resolve(scan,&sticker,resolved));
    assert(!board_game_expect(scan,buffer,6,empty));
    scan=board_game_open();
    assert(board_game_resolve(scan,&sticker,resolved));
    now+=350;
    assert(!board_game_resolve(scan,&other,resolved));
    assert(!board_game_resolve(scan,&sticker,resolved));
    assert(!begin(invalid));
    Octet one[SLOTS]={0,1,0,0,0};
    scan=board_game_open();
    assert(scan);
    now+=350;
    assert(!board_game_expect(scan,buffer,6,one)); /* delayed native discovery */
    scan=board_game_open();
    board_disconnected(now);
    assert(board_begin_play(now,true,true) && !board_game_expect(scan,buffer,6,one));
    assert(open_slot(1,1));
    old=scan;
    assert(board_game_add(old,1,&sticker,0));
    assert(!board_game_add(scan,1,&other,0)); /* one shared cursor */
    assert(open_slot(1,1) && board_game_add(scan,1,&original,21211));
    memset(summary,0xa7,sizeof summary);
    buffer[0].slot=255;
    assert(!board_game_summary(scan,summary,sizeof summary));
    for (unsigned i=0;i<sizeof summary;++i) assert(summary[i]==0xa7);
    assert(open_slot(1,1) && board_game_add(scan,1,&original,21211));
    buffer[0].slot=0;
    length=99;
    assert(!board_game_stack(scan,0,list,sizeof list,&length) && length==99);
    assert(open_slot(1,0));
    board_game_end(old);
    report(NULL,1,0,0);
    board_game_end(scan);
    assert(!board_game_summary(scan,summary,sizeof summary));
    assert(!open_slot(1,7));
    assert(open_slot(1,2));
    assert(board_game_add(scan,1,&sticker,0));
    memset(summary,0xa7,sizeof summary);
    assert(!board_game_summary(scan,summary,sizeof summary));
    assert(!board_game_stack(scan,1,list,sizeof list,&length));
    assert(!board_game_add(scan,1,&sticker,0)); /* duplicate physical ID */
    assert(!board_game_summary(scan,summary,sizeof summary));
    for (unsigned i=0;i<sizeof summary;++i) assert(summary[i]==0xa7);
    assert(open_slot(1,2) && board_game_add(scan,1,&sticker,0));
    assert(board_game_add(scan,1,&other,0)); /* distinct physical IDs, same CTI */
    report(NULL,1,id,id);
    assert(memcmp(detail+2,detail+12,8)); /* same print, different game IDs */
    length=99;
    detail[0]=99;
    assert(!board_game_details(scan,1,native,2,detail,sizeof detail-1,&length));
    assert(!board_game_details(scan,1,native,1,detail,sizeof detail,&length));
    native[1].original_id[0]=1;
    assert(!board_game_details(scan,1,native,2,detail,sizeof detail,&length));
    native[1].original_id[0]=0;
    native[1].uid[0]^=1;
    assert(!board_game_details(scan,1,native,2,detail,sizeof detail,&length));
    assert(detail[0]==99 && length==99);
    /* Different manufacturer, same low serial and printed ID. Never merge. */
    Field colliding=sticker;
    colliding.uid[6]=5;
    assert(open_slot(1,2) && board_game_add(scan,1,&sticker,0));
    assert(board_game_add(scan,1,&colliding,0));
    memcpy(native[1].uid,colliding.uid,8);
    assert(!board_game_details(scan,1,native,2,detail,sizeof detail,&length));
    assert(detail[0]==99 && length==99);
    length=99;
    list[0]=99;
    assert(!board_game_stack(scan,1,list,3,&length) && length==99 && list[0]==99);
    assert(!board_game_summary(scan,summary,sizeof summary-1));
    assert(!board_game_add(scan,1,&original,1));
    unsigned before=reads;
    assert(open_slot(1,1) && !board_game_add(scan,1,&original,0));
    assert(open_slot(1,1) && !board_game_add(scan,1,&sticker,id));
    assert(open_slot(1,1) && !board_game_add(scan,0,&sticker,0));
    assert(open_slot(1,1) && !board_game_add(scan,5,&sticker,0));
    assert(reads==before);
    assert(open_slot(1,1) && board_game_add(scan,1,&original,21211));
    assert(reads==before);
    old=scan;
    assert(open_slot(1,0) && !board_game_summary(old,summary,sizeof summary));
    report(NULL,1,0,0);
    now=UINT32_MAX-200;
    assert(open_slot(1,1) && board_game_add(scan,1,&sticker,0));
    now+=349;
    report(NULL,1,id,0);
    ++now;
    assert(!board_game_summary(scan,summary,sizeof summary));
    delay=15;
    assert(open_slot(1,2) && board_game_add(scan,1,&sticker,0));
    assert(!board_game_add(scan,1,&other,0));
    assert(!board_game_summary(scan,summary,sizeof summary));
    delay=0;
    mem[18]^=1;
    assert(open_slot(1,1) && !board_game_add(scan,1,&sticker,0));
    mem[18]^=1;
    Octet all[SLOTS]={1,1,1,1,1};
    assert(begin(all));
    for (unsigned i=0;i<SLOTS;++i) {
        Field item=original;
        item.uid[0]=(Octet)(10+i);
        assert(board_game_add(scan,(Octet)i,i==3 ? &sticker : &item,i==3 ? 0 : 200+i));
    }
    assert(board_game_summary(scan,summary,sizeof summary));
    for (unsigned i=0;i<SLOTS;++i) {
        unsigned offset=SLOTS+2*(SLOTS-1-i);
        assert(summary[i]==1 && summary[offset]*256u+summary[offset+1]==(i==3 ? id : 200+i));
    }
    linked=false;
    assert(!board_game_summary(scan,summary,sizeof summary));
    linked=true;
    assert(board_begin_play(now,true,true) && !board_game_summary(scan,summary,sizeof summary));
    assert(open_slot(2,0) && board_enable_nfc(now,true,true));
    assert(!board_game_summary(scan,summary,sizeof summary) && !open_slot(2,0));
    assert(board_begin_play(now,true,true) && open_slot(2,0));
    board_prepare_update(now);
    assert(!board_game_discover_v(scan,detail));
    assert(!board_game_resolve(scan,&sticker,resolved));
    assert(!board_game_summary(scan,summary,sizeof summary));
    assert(!board_game_stack(scan,2,list,sizeof list,&length));
    assert(!open_slot(2,0));
}

#ifdef GOLDEN_TEST_MODE
/* A fault latches for the boot. Each invocation is a fresh process. */
#ifdef GOLDEN_TEST_MAILBOX
static void mailbox_case(unsigned point) {
    if (point==1) held=1;
    else if (point==2) acknowledged=1;
    else if (point==3 || point==4) bad_completion=point-2;
    else if (point>=5) stall_at=point-4;
    Octet output[10],before[10];
    memset(output,0x42,sizeof output);
    memcpy(before,output,sizeof output);
    GameScan token=board_game_open();
    assert(token);
    if (!point) {
        assert(board_game_discover_v(token,output));
        assert(!held && !acknowledged && !submitted && starts==replies && step==16);
        printf("%u\n",starts);
        return;
    }
    assert(!board_game_discover_v(token,output) && !memcmp(output,before,sizeof output));
    assert(slrc610_faulted() && modes.isolated && modes.releases==1);
    if (point<3) {
        assert(!starts && !message && !size_word && !hw.transfers);
        assert(held==(point==1) && acknowledged==(point==2));
    } else if (point<5) {
        assert(starts==1 && acknowledged==(point==3 ? 2 : 1));
    } else {
        assert(held && !acknowledged && starts==stall_at && replies+1==starts);
        acknowledged=1; /* Completion after expiry must never be recycled. */
    }
    unsigned last=starts;
    assert(!board_begin_play(++now,true,true) && !board_game_open());
    board_prepare_update(++now);
    board_tick(++now,true,false);
    assert(board_nfc_stopped() && starts==last);
    if (point>=5) assert(held && acknowledged);
}
#endif

static void mode_fault(unsigned point) {
    bool isolated=true,update=false;
    unsigned sent=0,switches=2;
    switch (point) {
    case 1: case 2: case 3: case 4:
        modes.damage=point;
        if (point==2) switches=1;
        if (point==4) sent=16;
        isolated=point==2 || point==4;
        break;
    case 5: case 6:
        modes.failed=switches=point-4;
        if (point==6) sent=16;
        break;
    case 7: case 8:
        modes.interrupt=point-6;
        update=true;
        isolated=false;
        if (point==8) sent=16;
        break;
    case 9:
        hw.r[0]=7; /* The native reader is busy. */
        switches=0;
        isolated=false;
        break;
    case 10: case 11: case 12: case 13:
        modes.error=(unsigned[]){8,32,64,128}[point-10];
        sent=16;
        break;
    case 14: /* PR03 released the antenna before the window. */
        hw.r[0x28]=modes.original[0x28]=0x87;
        switches=0;
        isolated=false;
        break;
    case 15: /* The platform lost the field during mode selection. */
        modes.damage=15;
        isolated=false;
        break;
    default:
        assert((point>=0x28 && point<=0x39) ||
               (point>=0x48 && point<=0x5f && point!=0x49));
        modes.damage=point;
        sent=16;
    }
    Octet output[10],before[10];
    memset(output,0x42,10);
    memcpy(before,output,10);
    GameScan token=board_game_open();
    assert(token && !board_game_discover_v(token,output) && !memcmp(before,output,10));
    assert(modes.switches==switches && modes.releases==1 && step==sent);
    assert(slrc610_faulted()==isolated && modes.isolated==isolated);
    if (point==9) assert(hw.r[0]==7 && !hw.writes);
    if (point==14) assert(hw.r[0x28]==0x87 && !hw.writes);
    if (modes.failed) assert(hw.transfers>=1024 && hw.transfers<3000);
    unsigned transferred=hw.transfers;
    assert(board_begin_play(++now,true,true)==(!isolated && !update));
    board_prepare_update(now);
    board_tick(++now,true,false);
    assert(board_nfc_stopped() && !board_begin_play(++now,true,true));
    assert(!board_game_open() && hw.transfers==transferred);
}
#endif

int main(int argc,char **argv) {
    assert(argc==3 || argc==4);
    BoardIO io={.capabilities=CAP_V4,.current=tick,.exchange_v=air};
    model_install(&io,true);
    assert(board_init_slrc610(&io) && !open_slot(0,0));
    assert(board_begin_play(now,true,true));
    if (argc==4) {
        /* Each update permanently revokes custom traffic until a cold start. */
        FILE *first=fopen(argv[1],"rb");
        assert(first && !fseek(first,2,SEEK_SET));
        assert(fread(mem,1,sizeof mem,first)==sizeof mem && !fclose(first));
#ifdef GOLDEN_TEST_MAILBOX
        if (!strcmp(argv[2],"mailbox")) {
            unsigned point;
            assert(sscanf(argv[3],"%u",&point)==1);
            mailbox_case(point);
            return 0;
        }
#endif
#ifdef GOLDEN_TEST_MODE
        if (!strcmp(argv[2],"mode")) {
            unsigned point;
            assert(sscanf(argv[3],"%u",&point)==1);
            mode_fault(point);
            return 0;
        }
#endif
        assert(!strcmp(argv[2],"update") && sscanf(argv[3],"%u",&fail_step)==1);
        assert(fail_step && fail_step<=16);
        change=7;
        Octet output[10],before[10];
        memset(output,0x42,10);
        memcpy(before,output,10);
        GameScan token=board_game_open();
        assert(token && !board_game_discover_v(token,output) && !memcmp(before,output,10));
        assert(step==fail_step && !hw.tx && !hw.size);
        board_tick(++now,true,false);
        assert(board_nfc_stopped() && !board_begin_play(++now,true,true));
        assert(!board_game_open() && !board_game_discover_v(token,output) && step==fail_step);
        return 0;
    }
    FILE *in=fopen(argv[1],"rb"), *out=fopen(argv[2],"wb");
    assert(in && out);
    uint16_t id=0;
    for (unsigned i=0;i<440;++i) {
        Octet bytes[2];
        assert(fread(bytes,1,2,in)==2 && fread(mem,1,sizeof mem,in)==sizeof mem);
        id=(uint16_t)(bytes[0]*256u+bytes[1]);
        uint16_t base=id==21211 ? 45134 : 21211;
        assert(fwrite(bytes,1,2,out)==2);
        for (Octet s=0;s<SLOTS;++s) {
            Octet discovered[10]={0xaa,0};
            step=0;
#ifdef GOLDEN_TEST_MODE
            unsigned before=modes.switches;
#endif
            scan=board_game_open();
            assert(scan && board_game_discover_v(scan,discovered) && step==16);
#ifdef GOLDEN_TEST_MODE
            assert(modes.switches==before+2 && !modes.isolated && hw.tx_mode==7 && hw.rx_mode==7);
#endif
            board_game_end(scan);
            /* The smaller build returns only one replacement to the native game. */
            Octet resolved[8];
            scan=board_game_open();
            assert(board_game_resolve(scan,&sticker,resolved));
            board_game_end(scan);
            assert(open_slot(s,1) && board_game_add(scan,s,&sticker,0));
            assert(!memcmp(buffer[0].uid,sticker.uid,8) && buffer[0].uid_length==8);
            report(out,s,id,0);
            assert(!memcmp(discovered,detail,10));
            assert(!memcmp(resolved,detail+2,8));
            assert(open_slot(s,2) && board_game_add(scan,s,&original,base));
            assert(board_game_add(scan,s,&sticker,0));
            report(out,s,base,id);
            assert(!memcmp(resolved,detail+GAME_DETAIL_BYTES+2,8));
            assert(open_slot(s,2) && board_game_add(scan,s,&sticker,0));
            assert(board_game_add(scan,s,&original,base));
            report(out,s,id,base);
            assert(!memcmp(resolved,detail+2,8));
            assert(open_slot(s,1) && board_game_add(scan,s,&original,base));
            report(out,s,base,0);
        }
    }
    assert(fgetc(in)==EOF);
    assert(!fclose(in) && !fclose(out));
    discovery_limits();
    limits(id);
    puts("Game data passed: 440 cards x 5 slots, both mixed orders, same-card duplicates, stale scans and revocation.");
    return 0;
}
