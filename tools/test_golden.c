#include "../firmware/golden.h"
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <assert.h>
#include <stdio.h>
#include <string.h>

static Golden board;
static Image memory, expected, previous;
static unsigned writes;
static uint32_t now, session;
static Presence presence;
static bool live, blocked, bad_write, drop_last;
static uint8_t tag[] = {1,2,3,4,8,1,4,0xe0};

static Presence scan(uint8_t slot, uint8_t uid[8]) {
    assert(slot==2);
    memcpy(uid, tag, 8);
    return presence;
}
static bool read_tag(const uint8_t uid[8], Image data) {
    assert(memcmp(uid,tag,8)==0);
    memcpy(data,memory,USER_BYTES);
    return !blocked;
}
static bool write_tag(const uint8_t uid[8], uint8_t block, const uint8_t data[4]) {
    assert(!memcmp(uid,tag,8) && block<79 && presence==ONE_SLIX2 && live);
    writes++;
    if (bad_write) return false;
    if (drop_last && block==USER_BYTES/4-1) return true;
    memcpy(memory+4*block,data,4);
    return true;
}
static bool current(uint32_t *ms) { *ms=now; return live; }
static const Reader reader = {.scan=scan,.read=read_tag,.write4=write_tag,.current=current};

static void tick(unsigned ms, bool down) {
    now+=ms;
    golden_tick(&board,&reader,now,live,down);
}
static void start(uint16_t id) {
    assert(board.phase==PLAY);
    writes=0;
    live=true;
    blocked=bad_write=drop_last=false;
    presence=EMPTY;
    assert(golden_begin(&board, ++session,id,2,now));
    assert(!golden_begin(&board,session,id,2,now));
    assert(golden_light(&board,now).color==GOLDEN_BLUE);
    tick(65,false);
    assert(board.phase==PLACE);
    presence=ONE_SLIX2;
}
static void arm(void) {
    tick(10,false);
    assert(board.phase==REVIEW && writes==0);
    golden_contact(&board,session,now,true);
    tick(10,false);
    assert(board.phase==READY);
}
static void confirm(void) {
    tick(20,true);
    tick(120,false);
    assert(board.phase==WRITE && writes==0);
}
static void finish(Result r) {
    assert(board.result==r);
    if (live && (r==REJECTED || r==UNVERIFIED)) {
        assert(board.phase==COPY_FAILED);
        unsigned count=writes;
        tick(1300,false);
        assert(board.phase==COPY_FAILED && writes==count);
        golden_cancel(&board,now);
    }
    assert(board.phase==RESULT);
    assert(golden_light(&board,now).color==(r==VERIFIED ? GOLDEN_GREEN : GOLDEN_RED));
    tick(1300,false);
    assert(board.phase==PLAY && golden_light(&board,now).color==GOLDEN_OFF);
    assert(!golden_begin(&board,session,42,2,now));
    live=true;
    tick(200,false);
    assert(board.phase==PLAY);
}

int main(int argc, char **argv) {
    assert(argc==2);
    Golden pulse={.phase=PLACE};
    for (unsigned t=0; t<1000; ++t) {
        Cue c=golden_light(&pulse,t);
        assert(c.color==GOLDEN_BLUE && c.level==40u+(t<500 ? t : 1000-t)*215UL/500u);
    }
    FILE *vectors=fopen(argv[1],"rb");
    assert(vectors);
    uint16_t last=0;
    for (int i=0; i<440; i++) {
        int hi=fgetc(vectors),lo=fgetc(vectors);
        assert(hi>=0 && lo>=0);
        uint16_t id=(uint16_t)(hi*256+lo);
        assert(fread(expected,1,USER_BYTES,vectors)==USER_BYTES);
        assert(golden_read(expected)==id);
        /* Every single-bit change in the compact payload must fail on the board. */
        Octet *record=expected+6+expected[5]-COMPACT_BYTES;
        assert(golden_read_compact(record)==id);
        for (unsigned b=0;b<COMPACT_BYTES;b++) {
            for (unsigned bit=1;bit<=128;bit<<=1) {
                record[b]^=bit;
                assert(!golden_read_compact(record));
                record[b]^=bit;
            }
        }
        start(id);
        arm();
        assert(board.previous==last && board.blank==(i==0));
        assert(golden_light(&board,now).color==(i ? GOLDEN_AMBER : GOLDEN_BLUE));
        confirm();
        for (int n=0; n<82 && board.phase==WRITE; n++) tick(10,false);
        assert(board.phase==VERIFY);
        assert(golden_light(&board,now).color==GOLDEN_VIOLET);
        tick(10,false);
        finish(VERIFIED);
        assert(!memcmp(memory,expected,USER_BYTES));
        for (int j=0; j<USER_BYTES; j++) {
            memory[j]^=0x80;
            assert(!golden_read(memory));
            memory[j]^=0x80;
        }
        last=id;
    }
    assert(fgetc(vectors)==EOF);
    fclose(vectors);
    memcpy(previous,memory,USER_BYTES);
    uint16_t id=last==21211 ? 45134 : 21211;

    start(id); arm(); tick(50,true); tick(2010,true); tick(50,false);
    finish(CANCELED); assert(!writes);
    start(id); arm(); live=false; tick(100,false);
    finish(CANCELED); assert(!writes);
    start(id); arm(); tick(3001,false);
    finish(CANCELED); assert(!writes);
    start(id); presence=UNSAFE; tick(20,false);
    finish(REJECTED); assert(!writes);
    start(id); blocked=true; tick(20,false);
    finish(REJECTED); assert(!writes);
    start(id); arm(); tick(20,true); tag[0]++; tick(110,false);
    finish(REJECTED); assert(!writes); tag[0]--;
    start(id); arm(); tick(20,true); memory[10]^=1; tick(90,false);
    finish(REJECTED); assert(!writes); memory[10]^=1;
    start(id); tick(80,true); golden_contact(&board,session,now,true);
    tick(120,false); assert(!writes && board.phase==READY);
    golden_cancel(&board,now); finish(CANCELED);
    assert(!memcmp(memory,previous,USER_BYTES));
    start(id); arm(); confirm(); bad_write=true; tick(50,false);
    finish(UNVERIFIED); assert(writes==1);
    start(id); arm(); confirm(); tick(50,false); live=false; tick(50,false);
    finish(UNVERIFIED); assert(writes==1 && golden_read(memory)==0);
    start(id); arm(); confirm(); tick(50,false); presence=EMPTY; tick(20,false);
    finish(UNVERIFIED); assert(writes==1);
    memset(memory,0,sizeof memory);
    start(id); arm(); confirm();
    while(board.phase==WRITE) tick(10,false);
    memory[20]^=1; tick(10,false); finish(UNVERIFIED);

    /* An acknowledged but lost write in the final raw block must fail,
     * even when the entire message and the other 65 tail blocks match. */
    memset(memory,0xa5,USER_BYTES);
    start(id); arm(); confirm(); drop_last=true;
    for (int n=0;n<82 && board.phase==WRITE;n++) tick(10,false);
    assert(board.phase==VERIFY && memory[USER_BYTES-1]==0xa5);
    for (unsigned n=MAPPED_BYTES;n<USER_BYTES-4;n++) assert(!memory[n]);
    tick(10,false); finish(UNVERIFIED);
    assert(!golden_read(memory));
    start(id); arm(); confirm();
    for (int n=0;n<82 && board.phase==WRITE;n++) tick(10,false);
    assert(board.phase==VERIFY && writes==3);
    tick(10,false); finish(VERIFIED);
    assert(golden_read(memory)==id);
    for (unsigned n=MAPPED_BYTES;n<USER_BYTES;n++) assert(!memory[n]);
    start(id); presence=EMPTY;
    for (int i=0; i<45; i++) {
        golden_contact(&board,session,now,false);
        tick(1000,false);
    }
    finish(CANCELED);
    printf("440 Android images verified and regenerated. Board safety tests passed.\n");
    return 0;
}
