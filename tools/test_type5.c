/* Exercise the actual ISO 15693 block path and built-in catalog. No SDK
 * NDEF, external catalog or phone callbacks. Synthetic radio and buttons. */
#include "../firmware/board.h"
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "reader_model.h"
#ifdef GOLDEN_TEST_PIO
#include "pio_model.h"
#endif

static Field field={MAPPED_V4,{1,2,3,4,5,6,2,0xe0},256,true,8};
static uint32_t now, session;
static unsigned slot, reads, writes, cut, drop, locked, short_at, stop_read;
static bool busy, stopped, updating, short_status, error_status;
static unsigned protected_page, permissions;
static unsigned groups;
static unsigned bad_probe, probe_count, target_fault;
static bool refused;
static Octet saved[320];
static Octet mem[320], status[STATUS_BYTES];
static bool inventory(Field v[SLOTS]) {
    assert(busy && !stopped);
    for (unsigned i=0;i<SLOTS;i++) v[i].kind=NO_TAG;
    v[slot]=field;
    return true;
}
static bool timer(uint32_t *t) {
    *t=now;
#ifdef GOLDEN_TEST_PIO
    *t+=pio_calls()*us_per_pio/1000u;
#endif
    return true;
}
static void control(bool active) { assert(active!=busy); busy=active; }
static void light(Octet s,Cue cue,Octet level) {
    assert(s==slot && level==cue.level/2 && busy);
    if (stopped) assert(!updating && (cue.color==GOLDEN_RED || cue.color==GOLDEN_OFF));
}
static void halt(void) {
    stopped=true;
    if (updating) board_prepare_update(now);
    else board_disconnected(now);
}
static unsigned exchange(const Octet *q,unsigned n,Octet *r,unsigned cap) {
    assert(!stopped && n>=3);
    assert(!refused);
    if (q[1]==1 || q[1]==0x2b) {
        unsigned size=model_info_v(&field,q,n,r,cap);
        if (!busy || !target_fault) return size;
        if (q[1]==1) ++probe_count;
        if (probe_count!=bad_probe || (q[1]==1)!=(target_fault<=3)) return size;
        memcpy(saved,mem,sizeof mem);
        refused=true;
        switch (target_fault) {
        case 1: r[2]^=1; break;  /* different sticker */
        case 2: r[0]=1; break;
        case 3: return size-1;
        case 4: r[9]^=1; break;  /* UID in system information */
        case 5: r[1]^=1; break;  /* partial fields */
        case 6: r[10]^=1; break; /* DSFID */
        case 7: r[12]++; break;  /* capacity still ample, but different */
        case 8: r[12]=11; break; /* too few blocks */
        case 9: r[13]=7; break;  /* eight-byte blocks */
        case 10: return size-1;
        }
        return size;
    }
    assert(n>=11);
    if (q[1]==0xab || q[1]==0xb8) {
        assert(busy && q[0]==0x22 && q[2]==4 && !memcmp(q+3,field.uid,8));
        memset(r,0,cap);
        if (q[1]==0xab) {
            assert(n==11 && cap==8 && field.uid[5]==1);
            r[2]=protected_page ? 2 : 0;
        } else {
            assert(n==13 && cap==13 && field.uid[5]==2);
            assert(q[11]==1 && q[12]==11);
            ++permissions;
            if (protected_page) r[protected_page]=4;
            if (error_status) r[0]=1;
            if (short_status) return cap-1;
        }
        return cap;
    }
    assert(!memcmp(q+2,field.uid,8));
    unsigned block=q[10];
    assert(block<=12);
    r[0]=0;
    if (q[1]==0x23) {
        assert(n==12 && q[0]==0x62 && mem[3]==1 && field.uid[5]==1 && field.uid[6]==4);
        assert((block==1 && q[11]==7) || (block==9 && q[11]==3));
        unsigned count=1u+q[11], length=1u+5u*count;
        assert(cap>=length && block+count<=13);
        for (unsigned j=0;j<count;++j) {
            r[1+5*j]=(block+j==locked);
            memcpy(r+2+5*j,mem+4*(block+j),4);
        }
        ++groups;
        if (++reads==stop_read) halt();
        return reads==short_at ? length-1 : length;
    }
    if (q[1]==0x20) {
        assert(q[0]==0x62 && n==11 && cap==6);
        r[1]=(!block || block==locked);
        memcpy(r+2,mem+block*4,4);
        if (++reads==stop_read) halt();
        return reads==short_at ? 5 : 6;
    }
    assert(busy && q[0]==0x22 && q[1]==0x21 && n==15 && cap>=1);
    assert(block && block!=locked && !protected_page);
    ++writes;
    if (writes==1) assert(block==1 && !q[12] && q[13]==0xfe);
    else assert(mem[4]==3 && mem[5]==0 && mem[6]==0xfe);
    if (writes!=drop) memcpy(mem+block*4,q+11,4);
    if (writes==cut) halt();
    return 1;
}
static bool command(Octet op,uint16_t value,Octet option) {
    if (op==BEGIN_WRITE) ++session;
    Octet p[]={1,op,(Octet)(session>>24),(Octet)(session>>16),
               (Octet)(session>>8),(Octet)session,(Octet)(value>>8),(Octet)value,option};
    return board_command(p,sizeof p,now,true);
}
static Phase tick(unsigned ms,bool press) {
    board_tick(now+=ms,true,press);
    board_status(status);
    return (Phase)status[6];
}
static void done(Result result) {
    if (status[7]!=result)
        fprintf(stderr,"Session %lu expected %d received %d, writes %u, drop %u, cut %u\n",
                (unsigned long)session,(int)result,(int)status[7],writes,drop,cut);
    assert(status[7]==result && busy);
    if (status[6]==COPY_FAILED) {
        assert(result==REJECTED || result==UNVERIFIED);
        assert(command(EXIT_WRITE,0,0));
    } else assert(status[6]==RESULT);
    assert(tick(1300,false)==PLAY && !busy);
}
static void blank(void) {
    memset(mem,0,sizeof mem);
    memset(mem+MAPPED_BYTES,0xa7,sizeof mem-MAPPED_BYTES);
    mem[0]=0xe1; mem[1]=0x40; mem[2]=31; mem[3]=1; mem[4]=3; mem[6]=0xfe;
    groups=reads=writes=locked=short_at=drop=cut=stop_read=0;
    field=(Field){MAPPED_V4,{1,2,3,4,5,6,2,0xe0},256,true,8};
}
static void reject(void) {
    assert(command(BEGIN_WRITE,21211,(Octet)slot));
    assert(tick(1,false)==COPY_FAILED && !writes);
    done(REJECTED);
}
static void arm(uint16_t id,uint16_t old,bool empty) {
    assert(command(BEGIN_WRITE,id,(Octet)slot));
    assert(tick(1,false)==REVIEW && status[9]==ONE_MAPPED_V4);
    assert(status[12]*256u+status[13]==old && (status[14]&1)==empty);
    assert(!command(PREVIEW_SEEN,old,empty?2:1));
    assert(command(PREVIEW_SEEN,old,empty?1:2));
    assert(tick(1,false)==READY && tick(5,true)==READY && !writes);
    assert(tick(90,false)==WRITE);
}
static void finish_write(void) {
    for (int i=0;i<16;i++) if (tick(5,false)>=RESULT) return;
    assert(0);
}
static void boundaries(void) {
    for (unsigned i=MAPPED_BYTES;i<sizeof mem;i++) assert(mem[i]==0xa7);
    assert(mem[0]==0xe1 && mem[1]==0x40 && mem[2]==31 && mem[3]==1);
}
/* Keep the platform inventory stable while only the on-air reply changes.
 * Cover the six snapshot checks and thirteen immediately before writes. */
static void target_faults(void) {
    static const unsigned prior[]={0,0,0,0,1,1,2,3,4,5,6,7,8,9,10,11,12,12,13};
    for (unsigned point=1;point<=19;++point) {
        for (unsigned failure=1;failure<=10;++failure) {
            blank();
            bad_probe=point;
            probe_count=0;
            target_fault=failure;
            refused=false;
            assert(command(BEGIN_WRITE,21211,(Octet)slot));
            if (tick(1,false)==REVIEW) {
                assert(command(PREVIEW_SEEN,0,1));
                assert(tick(1,false)==READY && tick(5,true)==READY);
                if (tick(90,false)==WRITE) finish_write();
            }
            assert(refused && probe_count==point && writes==prior[point-1]);
            assert(!memcmp(saved,mem,sizeof mem));
            if (writes && writes<13) assert(!mem[5]);
            boundaries();
            done(point<4 ? REJECTED : UNVERIFIED);
            assert(!memcmp(saved,mem,sizeof mem));
            target_fault=0;
            refused=false;
        }
    }
    puts("190 live target mismatches and short replies stopped before further tag access.");
}

static void mapped_icode(bool slix2) {
    blank();
    field.uid[6]=4; field.uid[5]=1; field.uid[4]=slix2 ? 8 : 16;
    field.capacity=slix2 ? USER_BYTES : 112;
    mem[2]=slix2 ? 39 : 13;
}
static void check_icode(bool slix2) {
    mapped_icode(slix2);
    for (locked=1;locked<=12;++locked) reject();
    locked=0;
    for (unsigned batch=2;batch<=3;++batch) {
        short_at=reads+batch;
        reject();
        assert(reads==short_at);
    }
    mapped_icode(slix2);
    Octet cc[4];
    memcpy(cc,mem,4);
    arm(21211,0,true);
    finish_write();
    done(VERIFIED);
    assert(!memcmp(cc,mem,4) && writes>0);
    for (unsigned i=MAPPED_BYTES;i<sizeof mem;i++) assert(mem[i]==0xa7);
    unsigned before=reads, multi=groups;
    locked=9;
    assert(board_game_card(&field,0)==21211 && reads==before+3 && groups==multi+2);
    locked=0;
    mem[3]=0;
    before=reads; multi=groups;
    assert(board_game_card(&field,0)==21211 && reads==before+13 && groups==multi);
    mem[3]=1;
    field.capacity+=4;
    before=reads;
    assert(board_game_card(&field,0)==21211 && reads==before+13 && groups==multi);
    mapped_icode(slix2);
    arm(21211,0,true);
    locked=8;
    finish_write();
    assert(!writes);
    done(REJECTED);
}
static void interrupt(unsigned point, bool update) {
    blank();
    arm(21211,0,true);
    updating=update;
    if (point<=13) cut=point;
    else stop_read=reads+1+(point-14)*13; /* last pre-write, cleared, body, final */
    finish_write();
    unsigned issued=point<=13 ? point : point==14 ? 0 : point==15 ? 1 : point==16 ? 12 : 13;
    assert(stopped && writes==issued && status[7]==(issued ? UNVERIFIED : CANCELED));
    boundaries();
    assert(!status[1] && !status[15] && !board_game_card(&field,0));
    if (update) {
        assert(!board_nfc_stopped());
        board_tick(++now,true,false);
        assert(board_nfc_stopped() && !busy && !board_begin_play(++now,true,true));
        assert(!board_enable_nfc(now,true,true));
        return;
    }
    done(issued ? UNVERIFIED : CANCELED);
    stopped=false;
    assert(board_begin_play(++now,true,true));
    assert(board_game_card(&field,0)==(issued==13 ? 21211 : 0));
    assert(board_enable_nfc(++now,true,true));
}
int main(int argc,char **argv) {
    BoardIO driver={.capabilities=CAP_V4|WRITE_V4, .inventory=inventory, .exchange_v=exchange,
                    .current=timer, .exclusive=control, .light=light};
    const Field original={.kind=ORIGINAL};
#if GOLDEN_MAPPED_ONLY
    /* Simulate a platform that advertises every transport. */
    driver.capabilities=UINT16_MAX;
    assert(sizeof(Image)==52);
    if (argc==3 && !strncmp(argv[2],"caps-",5)) {
        unsigned bits;
        assert(sscanf(argv[2]+5,"%u",&bits)==1 && bits<128);
        if (!(bits&1)) driver.capabilities&=~CAP_V4;
        if (!(bits&2)) driver.capabilities&=~WRITE_V4;
        if (!(bits&4)) driver.exchange_v=NULL;
        if (!(bits&8)) driver.inventory=NULL;
        if (!(bits&16)) driver.current=NULL;
        if (!(bits&32)) driver.light=NULL;
        if (!(bits&64)) driver.exclusive=NULL;
        assert(board_init_slrc610(&driver));
        assert(board_enable_nfc(5,true,true));
        board_status(status);
        unsigned expected=(bits&5)==5 ? CAP_V4 : 0;
        if (bits==127) expected|=WRITE_V4;
        assert(status[1]+256u*status[15]==expected);
        board_prepare_update(6);
        board_status(status);
        assert(!reads && !writes && !status[1] && !status[15]);
        return 0;
    }
#endif
    assert(argc==2 || argc==3);
#ifdef GOLDEN_TEST_PIO
    install_pio(&driver);
#else
    model_install(&driver,true);
#endif
    assert(board_init_slrc610(&driver));
    blank();
    assert(!board_game_card(&field,0) && !board_begin_play(0,true,false));
    assert(board_game_card(&original,21211)==21211);
    assert(!board_game_card(&original,0) && !reads && !writes);
    assert(board_begin_play(1,true,true));
    board_status(status);
    assert(!status[1] && status[15]==CAP_V4/256);
    assert(!command(BEGIN_WRITE,21211,0) && !reads && !writes);
    assert(board_enable_nfc(2,true,true));
    now=3;
    if (argc==3 && !strcmp(argv[2],"target-faults")) {
        target_faults();
        return 0;
    }
#if GOLDEN_MAPPED_ONLY
    board_status(status);
    assert(!status[1] && status[15]==(CAP_V4|WRITE_V4)/256);
    if (argc==3 && !strcmp(argv[2],"profile")) {
        field=(Field){SLIX2,{1,2,3,4,8,1,4,0xe0},USER_BYTES,true,8};
        assert(golden_slix2(field.uid) && !board_game_card(&field,0));
        reject();
        field.kind=DEDICATED_V;
        field.uid[6]=5;
        assert(!board_game_card(&field,0));
        reject();
        field.kind=ORIGINAL;
        assert(board_game_card(&field,21211)==21211);
        reject();
        assert(!hw.sent && !hw.transfers && !reads && !writes);
        return 0;
    }
#endif
#ifdef GOLDEN_TEST_MODE
    if (argc==3 && !strcmp(argv[2],"restore")) {
        arm(21211,0,true);
        for (unsigned n=0;n<16 && status[6]!=VERIFY;++n) tick(5,false);
        assert(status[6]==VERIFY && writes);
        unsigned committed=writes;
        modes.damage=0x2c;
        assert(tick(5,false)==RESULT && status[7]==UNVERIFIED);
        assert(modes.isolated && slrc610_faulted() && writes==committed);
        board_prepare_update(now);
        board_tick(++now,true,false);
        assert(board_nfc_stopped() && writes==committed && !busy);
        return 0;
    }
#endif
#ifdef GOLDEN_TEST_PACKED
    if (argc==3 && (!strcmp(argv[2],"busy") || !strcmp(argv[2],"timeout"))) {
        busy_port=!strcmp(argv[2],"busy");
        wait_for=1024;
        assert(!board_game_card(&field,0) && slrc610_faulted() && starts==1);
#ifdef GOLDEN_TEST_MAILBOX
        assert(!replies && !polls && !writes && held && !acknowledged);
#else
        assert(!replies && polls==(busy_port ? 0u : 1024u) && !writes);
#endif
        assert(!board_game_card(&field,0) && !board_begin_play(now,true,true));
        board_prepare_update(now);
        board_tick(++now,true,false);
        assert(board_nfc_stopped() && starts==1 && !replies);
        return 0;
    }
#ifndef GOLDEN_TEST_MAILBOX
    wait_for=1023; /* First complete reply arrives on the last allowed poll. */
#endif
#endif
#ifdef GOLDEN_TEST_COMMAND
    if (argc==3 && !strcmp(argv[2],"native-faults")) {
        /* Begin with a valid simulated tag so an accepted bad reply is visible. */
        arm(21211,0,true);
        finish_write();
        done(VERIFIED);
        assert(board_game_card(&field,0)==21211);
        writes=hw.sent=0;
        hw.rx_mode=1;
        assert(!board_game_card(&field,0) && !hw.sent);
        hw.rx_mode=0;
        hw.revoke_at=hw.calls+2;
        assert(!board_game_card(&field,0) && !hw.sent && hw.revoked);
        hw.revoked=false;
        hw.revoke_at=0;
        hw.late_at=hw.calls+2;
        assert(!board_game_card(&field,0) && !hw.sent);
        hw.late_at=hw.calls+3;
        assert(!board_game_card(&field,0) && hw.sent==1);
        hw.late_at=0;
        hw.sent=0;
        for (unsigned i=NO_GRANT;i<=BAD_REPLY;i++) {
            if (i==UNCERTAIN_BUS) continue;
            command_fault=(enum CommandFault)i;
            assert(!board_game_card(&field,0) && !hw.sent && last_grant && !last_grant());
            assert(!slrc610_faulted());
            command_fault=NORMAL_FRAME;
            assert(board_game_card(&field,0)==21211 && hw.sent && !writes);
            hw.sent=0;
        }
        command_fault=UNCERTAIN_BUS;
        assert(!board_game_card(&field,0) && slrc610_faulted() && !hw.sent);
        assert(!board_begin_play(now,true,true) && !writes);
        board_prepare_update(now);
        board_tick(++now,true,false);
        assert(board_nfc_stopped());
        return 0;
    }
#endif
#ifdef GOLDEN_TEST_PIO
    if (argc==3 && !strcmp(argv[1],"pio")) {
        unsigned point;
        assert(sscanf(argv[2],"%u",&point)==1);
        if (point==62 || point==63) {
            mapped_icode(point==63);
            us_per_pio=3;
            assert(command(BEGIN_WRITE,21211,(Octet)slot));
            assert(tick(1,false)==REVIEW && !writes && groups==2 && reads==3);
            printf("Mapped %s preview used %u PIO calls at 3 simulated us per call.\n",
                   point==63 ? "SLIX2" : "SLIX",pio_calls());
            return 0;
        }
        if (point>=59 && point<=61) {
            field.uid[6]=4; field.uid[5]=2; field.uid[4]=16;
            us_per_pio=point==59 ? 1 : point==60 ? 3 : 5;
            assert(command(BEGIN_WRITE,21211,(Octet)slot));
            Phase phase=tick(1,false);
            assert(!writes && !hw.size && !hw.tx && !slrc610_faulted());
            assert(pio_calls()==102*transactions);
            assert(permissions==1);
            /* Inventory and system information add 55 and 67 register transfers. */
            const unsigned preview=835+55+67;
            if (point<=60) {
                assert(phase==REVIEW && transactions==preview);
            } else {
                assert(phase==COPY_FAILED && status[7]==REJECTED && transactions<preview);
                assert(pio_calls()*us_per_pio>=350000);
            }
            printf("Mapped SLIX-S preview at %u simulated us per PIO call took %u calls, %s.\n",
                   us_per_pio,pio_calls(),point<=60 ? "preview ready" : "timeout before writing");
            return 0;
        }
        if (point==50) {
            arm(21211,0,true);
            lose_write=true;
            finish_write();
            assert(injecting && slrc610_faulted() && hw.tx);
            assert(status[7]==UNVERIFIED && !board_enable_nfc(now,true,true));
            unsigned at=pin_sets;
            board_prepare_update(++now);
            board_tick(++now,true,false);
            assert(!busy && board_nfc_stopped() && pin_sets==at);
            return 0;
        }
        if (pio_fault_checks(&field,&original,point)) return 0;
        const uint16_t sequence[SLOTS]={21211,22,189,210,315};
        for (slot=0;slot<SLOTS;++slot) {
            lines=TEST_CS | (slot%2 ? TEST_OUT : 0);
            arm(sequence[slot],slot ? sequence[slot-1] : 0,!slot);
            finish_write();
            done(VERIFIED);
            boundaries();
            assert(board_game_card(&field,0)==sequence[slot]);
            assert((lines&TEST_DRIVE)==(TEST_CS | (slot%2 ? TEST_OUT : 0)));
            writes=0;
        }
        slot=2;
        interrupt(1,true);
        assert(transactions && transactions==hw.transfers && rising==transactions*16u);
        printf("CSR PIO simulation passed %u transfers and %u rising edges including update during write.\n",
               transactions,rising);
        return 0;
    }
#endif
    if (argc==3) {
        if (!strcmp(argv[2],"staged")) {
            arm(21211,0,true);
            hw.stop_staged_write=true;
            finish_write();
            assert(hw.shutdown && !hw.tx && !hw.size && !writes && !slrc610_faulted());
            assert(status[7]==UNVERIFIED && mem[5]==0 && !board_nfc_stopped());
            board_tick(++now,true,false);
            assert(board_nfc_stopped() && !busy && !board_enable_nfc(++now,true,true));
            return 0;
        }
        unsigned point=0;
        assert(sscanf(argv[2],"%u",&point)==1 && point && point<=17);
        interrupt(point,true);
        return 0;
    }
    unsigned char expected[65536]={0};
    FILE *f=fopen(argv[1],"rb");
    assert(f);
    uint16_t old=0;
    for (unsigned i=0;i<440*SLOTS;i++) {
        if (i && i%440==0) rewind(f);
        Octet v[318];
        assert(fread(v,1,sizeof v,f)==sizeof v);
        uint16_t id=(uint16_t)(v[0]*256u+v[1]);
        if (i<440) { assert(!expected[id]); expected[id]=1; }
        slot=(i+i/440)%SLOTS;
        writes=0;
#ifdef GOLDEN_TEST_TRACE
        if (!i) {
            cycle=fopen(GOLDEN_MAPPED_ONLY ? "mapped-cycle.bin" : "reader-cycle.bin","wbx");
            assert(cycle);
        }
#endif
        arm(id,old,i==0);
        finish_write();
        done(VERIFIED);
        boundaries();
        assert(!memcmp(mem+4,v+6,48));
        board_disconnected(++now);
        assert(!board_game_card(&field,0));
        assert(board_begin_play(++now,true,true));
        assert(!command(BEGIN_WRITE,id,(Octet)slot));
        /* The writing session is gone. No Field or selected ID is given
         * to the new game. Discover the tag from the reader alone. */
        GameScan scan=board_game_open();
        Octet record[10]={0xaa,(Octet)slot};
        const Octet wanted[10]={0xaa,(Octet)slot,v[0],v[1],6,5,4,3,2,1};
        unsigned written=writes;
        assert(scan && board_game_discover_v(scan,record));
        assert(!memcmp(record,wanted,10) && writes==written);
        board_game_end(scan);
#ifdef GOLDEN_TEST_TRACE
        if (!i) {
            assert(!fclose(cycle));
            cycle=NULL;
        }
#endif
        assert(board_game_card(&field,0)==id);
        unsigned before=reads;
        assert(board_game_card(&original,45134)==45134);
        assert(!board_game_card(&original,0) && !board_game_card(&field,45134));
        assert(reads==before);
        assert(board_game_card(&field,0)==id);
        assert(board_enable_nfc(++now,true,true));
        old=id;
    }
    fclose(f);
    puts("Board write, disconnect and independent Type 5 discovery passed 440 IDs x 5 slots.");
#ifdef GOLDEN_TEST_PACKED
#ifdef GOLDEN_TEST_MAILBOX
    assert(starts==replies && polls==starts && !submitted && !held && !acknowledged);
#else
    assert(starts==replies && polls==starts+1023 && !submitted);
#endif
#ifdef GOLDEN_TEST_MODE
    assert(modes.switches==2*modes.releases && modes.releases>0 && !modes.isolated);
    printf("Verified original reader settings after %u writer and play windows.\n",modes.releases);
#else
    FILE *trace=fopen("register-pairs.bin","wbx");
    assert(trace && fwrite(observed,1,sizeof observed,trace)==sizeof observed);
    assert(!fclose(trace));
#endif
    printf("Packed interface completed %u register operations.\n",starts);
#endif
    for (unsigned i=0;i<65536;i++) assert(board_catalog_id((uint16_t)i)==(bool)expected[i]);
    assert(!command(BEGIN_WRITE,1,0));
    field.writable=false;
    mem[1]=0x43; locked=12;
    assert(board_game_card(&field,0)==old);
    writes=0; reject();
    field.writable=true; reject();
    mem[1]=0x40; reject();
    locked=0;
    mem[12]^=1;
    assert(!board_game_card(&field,0));
    blank(); mem[0]=0xe2; reject();
    blank(); mem[1]=0x48; reject();
    blank(); mem[2]=5; reject();
    blank(); mem[2]=32; reject();
    blank(); mem[3]=16; reject();
    /* A malformed or unrelated payload must not grant playback or skip
     * overwrite confirmation. It may be replaced on a writable mapping. */
    static const Octet prior[][2]={{4,0xfd},{5,46},{5,255},{6,0},{51,1}};
    for (unsigned i=0;i<sizeof prior/sizeof prior[0];++i) {
        blank();
        mem[prior[i][0]]=prior[i][1];
        assert(!board_game_card(&field,0));
        arm(21211,0,false);
        finish_write();
        done(VERIFIED);
        boundaries();
        assert(board_game_card(&field,0)==21211);
    }
    /* The same verified print must replace every old byte value at
     * each payload offset. Include fully zeroed and erased payloads. */
    Octet reference[MAPPED_BYTES];
    memcpy(reference,mem,sizeof reference);
    for (unsigned seed=0;seed<258;++seed) {
        blank();
        for (unsigned i=4;i<MAPPED_BYTES;++i)
            mem[i]=(Octet)(seed<256 ? (seed+73*i)&255u : seed==256 ? 0 : 255);
        assert(!board_game_card(&field,0));
        arm(21211,0,false);
        finish_write();
        done(VERIFIED);
        boundaries();
        assert(!memcmp(mem,reference,sizeof reference) && board_game_card(&field,0)==21211);
    }
    puts("258 confirmed overwrites covered all 256 values at every payload offset and preserved the boundaries.");
    blank(); short_at=13; reject();
    blank(); field.uid[6]=4; field.uid[5]=1; field.uid[4]=8;
    protected_page=1; reject();
    field.uid[5]=2; field.uid[4]=16;
    for (protected_page=1;protected_page<=12;++protected_page) reject();
    protected_page=0;
    short_status=true; reject(); short_status=false;
    error_status=true; reject(); error_status=false;
    assert(permissions==14);
    arm(21211,0,true);
    protected_page=6;
    finish_write();
    assert(!writes && permissions==17);
    done(REJECTED);
    protected_page=0;
    arm(21211,0,true); finish_write(); done(VERIFIED);
    boundaries();
    unsigned before_play=permissions;
    assert(board_game_card(&field,0)==21211 && permissions==before_play);
    check_icode(false);
    check_icode(true);
    puts("Mapped SLIX and SLIX2 groups passed all 12 locks, two short reads, readback, locked playback and CC checks.");
    blank(); mem[5]=3; mem[6]=1; mem[7]=2; mem[8]=3; mem[9]=0xfe;
    arm(21211,0,false); finish_write(); done(VERIFIED);
    boundaries();
    assert(board_game_card(&field,0)==21211);
    blank(); arm(21211,0,true); field.capacity=512; finish_write(); done(REJECTED);
    assert(!writes);
    blank(); arm(21211,0,true); locked=12; finish_write(); done(REJECTED);
    assert(!writes);
    for (unsigned i=1;i<=13;i++) {
        blank();
        /* A blank sticker already has the invalid marker. Start the first
         * fault with a nonempty message so dropping that write is observable. */
        if (i==1) { mem[5]=3; mem[6]=0xd0; mem[9]=0xfe; }
        drop=i;
        arm(21211,0,i!=1);
        finish_write(); done(UNVERIFIED);
        boundaries();
        assert(!board_game_card(&field,0));
        if (i==1) assert(writes==1 && mem[5]==3 && mem[6]==0xd0);
        else assert(!mem[5]);
    }
    for (unsigned i=1;i<=17;i++) interrupt(i,false);
    assert(hw.sent && !hw.tx && !hw.size && !slrc610_faulted());
    puts("Modeled Type 5 passed all 65536 catalog lookups, 440 IDs x 5 slots, normal play, locked media, 13 dropped writes and 17 disconnects.");
    return 0;
}
