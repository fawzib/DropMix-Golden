#include "../firmware/board.h"
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint8_t status[STATUS_BYTES], slot, lighting;
static Image saved;
static unsigned writes, accesses, inventory_calls, now;
static uint16_t length;
static bool known_ids[65536], playing=true, double_tag, protected_v, wrong_slot, fail_write;
static Field present;
static bool page_protected;
enum Fault { NORMAL, SCAN_DROP, READ_DROP, TORN, COMPLETE_DROP, MISSED_SLOT,
             SCAN_STALL, READ_STALL, WRITE_STALL, QUIET_DROP, FATAL_SCAN };
static enum Fault fault;
static unsigned tear_at;
static char interrupt;
static unsigned takeovers, releases, lights, lookups;
static bool inside_callback;

/* Deliver an updater request while the platform is still in a callback.
 * No other callback may be entered until we unwind. */
static void interrupt_at(char where) {
    assert(!inside_callback && !board_nfc_stopped());
    if (interrupt!=where) return;
    inside_callback=true;
    interrupt=0;
    board_prepare_update(now);
    assert(!board_nfc_stopped());
    inside_callback=false;
}

static bool known(uint16_t id) {
    lookups++;
    if (interrupt=='D') board_disconnected(now);
    interrupt_at('K');
    return known_ids[id];
}
static bool current(uint32_t *ms) {
    interrupt_at('C');
    *ms=now;
    return fault!=QUIET_DROP;
}
static unsigned latency;
static void delay(enum Fault which) {
    if (fault==which) {
        now+=latency;
        fault=NORMAL;
    }
}

static bool inventory(Field slots[SLOTS]) {
    assert(!playing);
    inventory_calls++;
    if (fault==FATAL_SCAN) _Exit(73);  /* Terminate this test process only. */
    interrupt_at('S');
    delay(SCAN_STALL);
    for (unsigned i=0; i<SLOTS; i++)
        if (fault!=MISSED_SLOT || i!=(slot+1u)%SLOTS) slots[i].kind=NO_TAG;
    if (fault==SCAN_DROP) board_disconnected(now);
    slots[slot]=present;
    if (wrong_slot) slots[(slot+1)%5].kind=ORIGINAL;
    return !double_tag;
}
static bool same_tag(Presence p, const uint8_t uid[8]) {
    return !memcmp(uid,present.uid,8) && ((present.kind==NDEF_TYPE2 && p==ONE_TYPE2)
        || (present.kind==NDEF_CLASSIC_1K && p==ONE_CLASSIC));
}
static bool read_a(Presence p, const uint8_t uid[8], uint8_t *data, uint16_t space, uint16_t *size) {
    assert(same_tag(p,uid));
    accesses++;
    if (length>space) return false;
    *size=length;
    memcpy(data,saved,length);
    interrupt_at('R');
    delay(READ_STALL);
    if (fault==READ_DROP) board_disconnected(now);
    return true;
}
static bool write_a(Presence p, const uint8_t uid[8], const uint8_t *data, uint16_t n) {
    assert(!playing && same_tag(p,uid));
    assert(n==45 && n<=present.capacity && present.writable);
    writes++;
    interrupt_at('W');
    if (fail_write) return false;
    if (fault==TORN) {
        memcpy(saved,data,tear_at);
        length=(uint16_t)tear_at;
        board_disconnected(now);
        return true; // An obsolete completion cannot revive the operation.
    }
    memcpy(saved,data,n);
    length=n;
    delay(WRITE_STALL);
    if (fault==COMPLETE_DROP) board_disconnected(now);
    return true;
}
static unsigned exchange(const uint8_t *p,unsigned n,uint8_t *out,unsigned space) {
    if (p[1]==0xab) {
        assert(present.kind==SLIX2 && n==11 && p[0]==0x22 && p[2]==4 && space>=8);
        assert(!memcmp(p+3,present.uid,8));
        memset(out,0,8);
        out[2]=page_protected ? 2 : 0;
        return 8;
    }
    assert(present.kind==SLIX2 && !memcmp(p+2,present.uid,8));
    accesses++;
    unsigned block=p[10];
    assert(block<79 && space);
    out[0]=0;
    if (p[1]==0x23) {
        interrupt_at('V');
        delay(READ_STALL);
        unsigned count=p[11]+1;
        assert(p[0]==0x62 && n==12 && count<=8 && block+count<=79 && space>=1+5*count);
        for (unsigned j=0; j<count; j++) {
            out[1+j*5]=(protected_v && j+block==78);
            memcpy(out+2+j*5,saved+4*(block+j),4);
        }
        if (fault==READ_DROP) board_disconnected(now);
        return 1+5*count;
    }
    assert(!playing && p[1]==0x21 && p[0]==0x22 && n==15 && present.writable);
    writes++;
    if (fail_write) return 0;
    memcpy(saved+4*block,p+11,4);
    delay(WRITE_STALL);
    if (fault==COMPLETE_DROP) board_disconnected(now);
    return 1;
}
static void light(uint8_t s,Cue cue,uint8_t ring) {
    lights++;
    interrupt_at('L');
    assert(!playing && s==slot && ring==cue.level/2);
    lighting=(uint8_t)cue.color;
}
static void exclusive(bool active) {
    assert(!inside_callback && playing==active);
    if (active) { takeovers++; interrupt_at('E'); }
    else releases++;
    playing=!active;
}

static uint32_t seq;
static bool request(uint8_t op, uint16_t value, uint8_t option) {
    uint8_t data[]={1,op,0,0,(uint8_t)(seq>>8),(uint8_t)seq,
                    (uint8_t)(value>>8),(uint8_t)value,option};
    return board_command(data,sizeof data,now,true);
}
static void tick(unsigned elapsed,bool connected,bool button,Phase phase) {
    now+=elapsed;
    board_tick(now,connected,button);
    board_status(status);
    if (status[6]!=phase)
        fprintf(stderr,"Expected phase %d, got %u (result %u, session %u, fault %d)\n",
                (int)phase,(unsigned)status[6],(unsigned)status[7],(unsigned)seq,(int)fault);
    assert(status[6]==phase && playing==(phase==PLAY));
}
static void begin(uint16_t id) {
    seq++;
    assert(request(BEGIN_WRITE,id,slot));
    assert(!request(BEGIN_WRITE,id,slot));
    assert(!playing);
}
static void result(Result expected) {
    assert(status[7]==expected);
    assert(lighting==(expected==VERIFIED ? GOLDEN_GREEN : GOLDEN_RED));
    if (status[6]==COPY_FAILED) {
        assert(expected==REJECTED || expected==UNVERIFIED);
        assert(request(EXIT_WRITE,0,0));
    }
    tick(1300,true,false,PLAY);
    assert(board_enable_nfc(now,true,true));
    assert(!request(BEGIN_WRITE,21211,slot));
}
static const Field type2={NDEF_TYPE2,{4,1,2,3,4,5,6,0},144,true,7};
static const Field type5={SLIX2,{1,2,3,4,8,1,4,0xe0},316,true,8};
// Synthetic UID. The measured Classic 1K profile has NdefFormatable only.
static const Field sample={CLASSIC_1K,{9,8,7,6},0,false,4};
// A separate hypothetical platform with working Classic NDEF support.
static const Field mapped={NDEF_CLASSIC_1K,{9,8,7,6},45,true,4};

/* Model a single application event loop with the same fatal reader on every
 * start. The harness supplies the reset and application events over stdin.
 * No BLE, watchdog, nonvolatile storage or loader is emulated. */
static int restart_test(void) {
    BoardIO driver={CAP_TYPE2|WRITE_TYPE2,known,inventory,NULL,read_a,write_a,
                    exclusive,light,current,NULL,NULL};
    fault=FATAL_SCAN;
    known_ids[21211]=true;
    assert(board_init(&driver));
    for (int event; (event=getchar())!=EOF;) {
        if (event=='?') {
            board_status(status);
            assert(playing && !status[1] && status[6]==PLAY);
            assert(!request(BEGIN_WRITE,21211,0) && !board_sticker_id(&type2));
            puts("idle");
        } else if (event=='n') {
            assert(board_enable_nfc(now,true,true));
            begin(21211);
        } else if (event=='d') board_disconnected(now);
        else if (event=='u') {
            board_prepare_update(now);
            assert(!board_nfc_stopped());
        } else return 2;
        fflush(stdout);
        board_tick(now+=10,event!='d',false);
        if (event=='u') {
            assert(board_nfc_stopped() && !board_enable_nfc(now,true,true));
            assert(!inventory_calls && !lookups && !accesses && !writes && !takeovers && !lights);
            puts("NFC stopped");
            return 0;
        }
    }
    return 3;
}

/* Each invocation starts in a clean process with the production firmware core.
 * Handoff means only that NFC has stopped. No Bluetooth loader is simulated. */
static int handoff(const char *file, char cut) {
    BoardIO driver={CAP_TYPE2|WRITE_TYPE2|CAP_V,known,inventory,exchange,read_a,write_a,
                    exclusive,light,current,NULL,NULL};
    uint8_t packet[INV_LENGTH];
    BoardSlot scan[INV_SLOTS]={0};
    FILE *f=fopen(file,"rb");
    assert(f);
    int hi=fgetc(f),lo=fgetc(f);
    assert(hi>=0 && lo>=0);
    uint16_t id=(uint16_t)(hi*256+lo);
    Image vector;
    assert(fread(vector,1,sizeof vector,f)==sizeof vector);
    fclose(f);
    known_ids[id]=true;
    present=type2;
    seq=1;
    if (cut=='B') board_prepare_update(now);
    assert(board_init(&driver)==(cut!='B'));
    assert(!board_enable_nfc(now,false,true) && !board_enable_nfc(now,true,false));
    assert(!request(BEGIN_WRITE,id,0) && !board_sticker_id(&present));
    assert(!board_observe(scan,1,2) && !board_read_report(packet,2,true));
    assert(!lookups && !lights && !inventory_calls && !accesses && !takeovers);
    if (cut!='B') {
        assert(board_enable_nfc(now,true,true));
        now=10;
        assert(board_observe(scan,5,now) && board_read_report(packet,now,true));
        interrupt='D';
        assert(!request(BEGIN_WRITE,id,0) && !takeovers);
        assert(!board_read_report(packet,now,true));
        assert(board_enable_nfc(now,true,true));
        interrupt=cut;
        if (cut=='T' || cut=='V') {
            if (cut=='T') {
                length=vector[5];
                memcpy(saved,vector+6,length);
                interrupt='K';
            } else present=type5;
            assert(!board_sticker_id(&present) && accesses==1 && !interrupt);
        } else if (cut=='K' || cut=='E') {
            assert(!request(BEGIN_WRITE,id,slot) && !interrupt);
            assert(takeovers==(unsigned)(cut=='E'));
        } else if (cut!='0') {
            assert(request(BEGIN_WRITE,id,0));
            assert(!board_read_report(packet,now,true));
            if (cut!='1') board_tick(now+=10,true,false);
            if (interrupt && cut!='1' && cut!='2') {
                assert(request(PREVIEW_SEEN,0,1));
                board_tick(now+=10,true,false);
                if (cut!='3') {
                    board_tick(now+=10,true,true);
                    board_tick(now+=80,true,false);
                    if (cut!='4') board_tick(now+=10,true,false);
                    if (cut=='6') board_tick(now+=10,true,false);
                }
            }
        }
        board_status(status);
        if (cut>='0' && cut<='6') {
            assert(status[6]==cut-'0');
            board_prepare_update(now);
        } else assert(!interrupt);
    }
    assert(writes==(unsigned)(cut=='5' || cut=='6' || cut=='W'));
    unsigned before=lights+inventory_calls+accesses+lookups+writes+takeovers;
    assert(!board_nfc_stopped());
    board_prepare_update(now);
    assert(!board_tick(now+=1,true,true) && board_nfc_stopped());
    assert(playing && takeovers==releases);
    board_status(status);
    assert(!status[1]);
    if (writes) assert(status[7]==(cut=='6' ? VERIFIED : UNVERIFIED));
    assert(!board_enable_nfc(now,true,true));
    assert(!board_observe(scan,now+1,now+2) && !board_read_report(packet,now,true));
    assert(!board_sticker_id(&present) && !request(BEGIN_WRITE,id,slot));
    for (unsigned i=0;i<100;i++) assert(!board_tick(now+=100,true,i%2==0));
    assert(before==lights+inventory_calls+accesses+lookups+writes+takeovers);
    return 0;
}

static int read_only(const char *file, char mode) {
    // No writer, inventory, game takeover or LED callbacks in this build.
    bool capable=mode=='R', classic=mode=='C';
    BoardIO probe={.capabilities=classic ? CAP_CLASSIC : capable ? CAP_TYPE2 : 0,
                   .known=known, .read_ndef=read_a};
    assert(board_init(&probe));
    assert(board_enable_nfc(now,true,true));
    FILE *f=fopen(file,"rb");
    assert(f);
    int hi=fgetc(f), lo=fgetc(f);
    uint16_t id=(uint16_t)(hi*256+lo);
    Image vector;
    assert(fread(vector,1,sizeof vector,f)==sizeof vector);
    fclose(f);
    known_ids[id]=true;
    length=vector[5];
    memcpy(saved,vector+6,length);
    present=type2;
    present.writable=false;
    seq=1;
    assert(!request(BEGIN_WRITE,id,2));
    assert(!board_sticker_id(&sample));
    present=sample;
    present.capacity=1024; // Mistaking raw size for capacity cannot enable NDEF.
    present.writable=true;
    assert(!board_sticker_id(&present));
    present=mapped;
    present.uid_length=7;
    assert(!board_sticker_id(&present));
    present=mapped;
    present.capacity=44;
    assert(!board_sticker_id(&present) && !accesses);
    present=type2;
    present.kind=OTHER; // Type A alone never implies NDEF support.
    assert(!board_sticker_id(&present));
    present.kind=NDEF_TYPE2;
    present.uid_length=4;
    assert(!board_sticker_id(&present));
    present.uid_length=7;
    present.capacity=44;
    assert(!board_sticker_id(&present) && !accesses);
    present.capacity=45;
    assert(board_sticker_id(&present)==(capable ? id : 0));
    assert(accesses==(unsigned)capable);
    present=mapped;
    present.writable=false;
    assert(board_sticker_id(&present)==(classic ? id : 0));
    assert(accesses==(unsigned)(capable || classic));
    known_ids[id]=false;
    assert(!board_sticker_id(&present));
    board_status(status);
    assert(status[1]==probe.capabilities && status[6]==PLAY && !writes && !inventory_calls);
    printf("Read-only %s. Unmapped Classic 1K rejected before NDEF I/O. Zero writes.\n",
           classic?"Classic NDEF":capable?"Type 2":"no reader capability");
    return 0;
}

static void prepare_write(uint16_t id) {
    length=0;
    memset(saved,0,sizeof saved);
    begin(id);
    tick(25,true,false,REVIEW);
    assert(request(PREVIEW_SEEN,0,1));
    tick(10,true,false,READY);
    tick(40,true,true,READY);
    tick(90,true,false,WRITE);
}

static void interrupt_tests(uint16_t id, bool type_a) {
    unsigned count=writes;
    fault=MISSED_SLOT;
    begin(id); tick(20,true,false,COPY_FAILED); result(REJECTED);
    for (enum Fault f=SCAN_STALL; f<=QUIET_DROP; f++) {
        fault=NORMAL;
        prepare_write(id);
        latency=3000;
        fault=f;
        tick(10,true,false,RESULT);
        if (f==QUIET_DROP) assert(!status[1]);
        result(f==WRITE_STALL ? UNVERIFIED : CANCELED);
        if (f==WRITE_STALL) count++;
        assert(writes==count);
    }
    fault=NORMAL;
    prepare_write(id);
    // Keep contact alive until the read itself crosses the 45-second limit.
    for (int i=0; i<22; i++) {
        now+=2000;
        assert(request(KEEP_ALIVE,0,0));
    }
    latency=1000;
    fault=READ_STALL;
    tick(10,true,false,RESULT); result(CANCELED);
    assert(writes==count);
    fault=SCAN_DROP;
    begin(id); tick(20,true,false,RESULT); result(CANCELED);
    fault=READ_DROP;
    begin(id); tick(20,true,false,RESULT); result(CANCELED);
    fault=NORMAL;
    prepare_write(id);
    fault=READ_DROP;
    tick(20,true,false,RESULT); result(CANCELED);
    fault=NORMAL;
    prepare_write(id);
    // A second writer changed the contents without changing the UID.
    length=1; saved[0]=7;
    tick(20,true,false,COPY_FAILED); result(REJECTED);
    assert(writes==count);
    prepare_write(id);
    fault=COMPLETE_DROP;
    tick(20,true,false,RESULT); result(UNVERIFIED);
    assert(writes==count+1);
    fault=NORMAL;
    prepare_write(id);
    for (int i=0; i<82 && status[6]==WRITE; i++) {
        board_tick(now+=10,true,false);
        board_status(status);
    }
    assert(status[6]==VERIFY);
    fault=READ_DROP;
    tick(10,true,false,RESULT); result(UNVERIFIED);
    fault=NORMAL;
    prepare_write(id);
    for (int i=0; i<82 && status[6]==WRITE; i++) {
        board_tick(now+=10,true,false);
        board_status(status);
    }
    assert(status[6]==VERIFY);
    latency=3000;
    fault=READ_STALL;
    tick(10,true,false,RESULT); result(UNVERIFIED);
    puts("Incomplete inventory, silent link loss and slow scan/read/write/verify stayed safe.");
    if (type_a) {
        count=writes;
        for (tear_at=0; tear_at<45; tear_at++) {
            prepare_write(id);
            fault=TORN;
            tick(20,true,false,RESULT); result(UNVERIFIED);
            fault=NORMAL;
            assert(!board_sticker_id(&present) && writes==count+tear_at+1);
        }
        puts("All 45 partial NDEF message lengths stayed unverified.");
    }
}

int main(int argc,char **argv) {
    assert(argc==3);
    char mode=argv[2][0];
    if (mode=='F') return restart_test();
    if (mode=='U') return handoff(argv[1],argv[2][1]);
    if (mode=='R' || mode=='N' || mode=='C') return read_only(argv[1],mode);
    bool classic=mode=='M', type_a=mode=='A'||classic;
    Field target=classic ? mapped : type_a ? type2 : type5;
    BoardIO driver={CAP_V|WRITE_V,known,inventory,exchange,read_a,write_a,exclusive,light,current,NULL,NULL};
    if (classic) driver.capabilities|=CAP_CLASSIC|WRITE_CLASSIC;
    else if (type_a) driver.capabilities|=CAP_TYPE2|WRITE_TYPE2;
    assert(board_init(&driver) && !board_init(&driver));
    assert(board_enable_nfc(now,true,true));
    board_status(status);
    assert(status[1]==driver.capabilities && playing);
    uint8_t cmd[]={1,BEGIN_WRITE,0,0,0,1,82,219,0};
    assert(!board_command(cmd,sizeof cmd,now,false));
    assert(!board_command(cmd,sizeof cmd-1,now,true));
    assert(!request(BEGIN_WRITE,1,0));
    assert(!request(BEGIN_WRITE,0,5));
    assert(!writes && !inventory_calls);
    FILE *f=fopen(argv[1],"rb");
    assert(f);
    for (int i=0; i<440; i++) {
        int hi=fgetc(f),lo=fgetc(f);
        assert(hi>=0 && lo>=0);
        uint16_t id=(uint16_t)(hi*256+lo);
        known_ids[id]=true;
        Image vector;
        assert(fread(vector,1,USER_BYTES,f)==USER_BYTES);
        slot=(uint8_t)(i%SLOTS);
        present=target;
        assert(!request(BEGIN_WRITE,65535,slot));
        begin(id);
        assert(!board_sticker_id(&present));
        tick(10,true,false,REVIEW);
        assert(lighting==GOLDEN_VIOLET);
        assert(!request(PREVIEW_SEEN,id,1));
        assert(!request(PREVIEW_SEEN,0,0));
        uint16_t old=(uint16_t)(status[12]*256+status[13]);
        assert(request(PREVIEW_SEEN,old,i ? 2 : 1));
        unsigned before=writes;
        tick(20,true,true,READY);   // Press was already down as READY began.
        tick(80,true,false,READY);  // Its release must not authorize the write.
        tick(50,true,true,READY);
        assert(lighting==(i ? GOLDEN_AMBER : GOLDEN_BLUE));
        tick(80,true,false,WRITE);
        assert(lighting==GOLDEN_AMBER && before==writes);
        for (int j=0; j<82 && status[6]==WRITE; j++) {
            now+=10;
            board_tick(now,true,false);
            board_status(status);
        }
        assert(status[6]==VERIFY && lighting==GOLDEN_VIOLET);
        tick(20,true,false,RESULT);
        result(VERIFIED);
        assert(writes>before);
        assert(board_sticker_id(&present)==id);
        if (type_a) {
            assert(length==vector[5] && !memcmp(saved,vector+6,length));
            assert(!golden_read_ndef(saved,length-1));
            saved[2]^=1;
            assert(!board_sticker_id(&present));
            saved[2]^=1;
        } else assert(!memcmp(saved,vector,USER_BYTES));
    }
    fclose(f);
    uint16_t id=21211;
    unsigned stable=writes, initial=accesses;
    present.kind=ORIGINAL;
    begin(id); tick(25,true,false,COPY_FAILED); result(REJECTED);
    assert(!board_sticker_id(&present));
    present=sample;
    begin(id); tick(10,true,false,COPY_FAILED); result(REJECTED);
    present.writable=true;
    present.capacity=1024;
    begin(id); tick(10,true,false,COPY_FAILED); result(REJECTED);
    present=classic ? type2 : mapped;
    assert(!board_sticker_id(&present));
    begin(id); tick(10,true,false,COPY_FAILED); result(REJECTED);
    present=type2;
    if (!type_a) {
        assert(!board_sticker_id(&present));
        begin(id); tick(10,true,false,COPY_FAILED); result(REJECTED);
    }
    present=target;
    present.capacity=44;
    begin(id); tick(10,true,false,COPY_FAILED); result(REJECTED);
    present=target;
    present.writable=false;
    begin(id); tick(10,true,false,COPY_FAILED); result(REJECTED);
    present.writable=true;
    double_tag=true;
    begin(id); tick(10,true,false,COPY_FAILED); result(REJECTED); double_tag=false;
    wrong_slot=true;
    begin(id); tick(10,true,false,COPY_FAILED); result(REJECTED); wrong_slot=false;
    assert(initial==accesses && stable==writes);
    if (!type_a) {
        protected_v=true;
        assert(board_sticker_id(&present)!=0);
        begin(id); tick(10,true,false,COPY_FAILED); result(REJECTED); protected_v=false;
        page_protected=true;
        assert(board_sticker_id(&present)!=0);
        begin(id); tick(10,true,false,COPY_FAILED); result(REJECTED); page_protected=false;
        assert(stable==writes);
    }
    begin(id); tick(10,true,false,REVIEW);
    assert(request(EXIT_WRITE,0,0));
    tick(10,true,false,RESULT); result(CANCELED);
    begin(id); tick(10,true,false,REVIEW); tick(50,true,true,REVIEW);
    tick(2050,true,true,RESULT); result(CANCELED);
    begin(id); tick(10,true,false,REVIEW); tick(3010,true,false,RESULT); result(CANCELED);
    begin(id); tick(10,true,false,REVIEW); tick(10,false,false,RESULT); result(CANCELED);
    assert(writes==stable);
    assert(board_sticker_id(&present));
    if (board_sticker_id(&present)==id) id=45134;
    begin(id); tick(30,true,false,REVIEW);
    assert(request(PREVIEW_SEEN,(uint16_t)(status[12]*256+status[13]),2));
    tick(10,true,false,READY);
    tick(25,true,true,READY); tick(75,true,false,WRITE);
    fail_write=true;
    tick(20,true,false,COPY_FAILED); result(UNVERIFIED);
    assert(writes==stable+1);
    fail_write=false;
    /* Lose the connection just after each possible write, including publishing
     * the NDEF length. Reconnect before the next tick. No retry or green light. */
    unsigned steps=0;
    for (unsigned cut=0; cut==0 || cut<=steps; cut++) {
        length=0;
        memset(saved,0,sizeof saved);
        begin(id);
        tick(30,true,false,REVIEW);
        assert(request(PREVIEW_SEEN,0,1));
        tick(10,true,false,READY);
        tick(40,true,true,READY);
        tick(110,true,false,WRITE);
        unsigned start=writes;
        do {
            now+=10;
            board_tick(now,true,false);
            board_status(status);
        } while (status[6]==WRITE && (!cut || writes-start<cut));
        if (cut==0) {
            steps=writes-start;
            assert(steps>0 && status[6]==VERIFY);
            tick(20,true,false,RESULT);
            result(VERIFIED);
        } else {
            board_disconnected(now);
            assert(!request(KEEP_ALIVE,0,0));
            tick(5,true,false,RESULT);
            result(UNVERIFIED);
            assert(writes==start+cut);
            assert(board_sticker_id(&present)==(cut==steps ? id : 0));
        }
    }
    /* A task scheduler can wrap its millisecond counter during a session. */
    now=UINT32_MAX-150;
    begin(id); tick(25,true,false,REVIEW);
    assert(request(PREVIEW_SEEN,id,2));
    tick(10,true,false,READY);
    tick(35,true,true,READY); tick(2050,true,true,RESULT);
    tick(1300,true,true,PLAY);
    assert(status[7]==CANCELED && !request(BEGIN_WRITE,id,slot));
    assert(board_tick(now+=25,true,true));
    assert(board_tick(now+=25,true,false));
    assert(!board_tick(now+=25,true,false));
    interrupt_tests(id,type_a);
    printf("Interrupted and immediately reconnected at %u write positions.\n",steps);
    printf("Board adapter %s: 440 IDs, five slots, guarded sessions and failures passed.\n",
           classic ? "simulated Classic 1K NDEF" : type_a ? "NDEF Type 2" : "ISO 15693");
    return 0;
}
