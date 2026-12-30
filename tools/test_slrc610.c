/* C3410 application contract with injected radio and user-bank storage.
 * Exercises production paths on the host. All identifiers are synthetic. */
#include "../firmware/board.h"
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "reader_model.h"

static uint32_t now, session;
static unsigned writes, reads, cut, slot;
static bool exclusive, locked, short_read, update, collide, fail, ignore_write, catalog[65536];
static Octet buffer[320], status[STATUS_BYTES];
static unsigned page_protected;
static bool stop_read, stopping;
static uint16_t ndef_size;
static Field tag;
static bool known(uint16_t id) { return catalog[id]; }
static bool current(uint32_t *t) { *t=now; return true; }
static bool inventory(Field slots[SLOTS]) {
    assert(exclusive && !stopping);
    for (unsigned i=0;i<SLOTS;i++) slots[i].kind=NO_TAG;
    slots[slot]=tag;
    return !collide;
}
static void control(bool active) { assert(active!=exclusive); exclusive=active; }
static void halt(void) {
    assert(!stopping);
    stopping=true;
    board_prepare_update(now);
}
static void observe_read(void) {
    assert(!stopping);
    if (stop_read) halt();
}
static void light(Octet s, Cue cue, Octet level) {
    assert(exclusive && s==slot && level==cue.level/2);
}
static void mutated(void) {
    assert(exclusive && tag.writable && !stopping);
    if (++writes==cut) {
        if (update) halt();
        else board_disconnected(now);
    }
}
static unsigned exchange(const Octet *p,unsigned len,Octet *r,unsigned cap) {
    if (p[1]==0xb8) {
        observe_read();
        assert(tag.kind==DEDICATED_V && tag.uid[5]==2 && !memcmp(p+3,tag.uid,8));
        assert(len==13 && p[0]==0x22 && p[2]==4 && !p[11] && p[12]==2 && cap==4);
        memset(r,0,cap);
        if (page_protected) r[page_protected]=4;
        return cap;
    }
    assert(tag.kind==DEDICATED_V && len>=11 && p[10]<3 && !memcmp(tag.uid,p+2,8));
    unsigned offset=p[10]*4;
    if (p[1]==0x20) {
        observe_read();
        assert(p[0]==0x62 && len==11 && cap>=6);
        reads++;
        r[0]=0; r[1]=locked && p[10]==2;
        memcpy(r+2,buffer+offset,4);
        return short_read ? 5 : 6;
    }
    assert(p[0]==0x22 && p[1]==0x21 && len==15 && cap>=1 && !locked);
    if (!ignore_write) memcpy(buffer+offset,p+11,4);
    mutated();
    r[0]=fail ? 1 : 0;
    return 1;
}
static unsigned read_words(const Octet serial[8],uint16_t *w) {
    observe_read();
    assert(tag.kind==ILTM_USER && !memcmp(serial,tag.uid,8));
    reads++;
    for (int i=0;i<6;i++) w[i]=(uint16_t)(buffer[2*i]*256u+buffer[2*i+1]);
    return short_read ? 5 : 6;
}
static bool write_word(const Octet serial[8],Octet unit,uint16_t word) {
    assert(tag.kind==ILTM_USER && !memcmp(serial,tag.uid,8) && unit<6);
    if (!ignore_write) {
        buffer[2*unit]=(Octet)(word>>8); buffer[2*unit+1]=(Octet)word;
    }
    mutated();
    return !fail;
}
static bool read_message(Presence p,const Octet uid[8],Octet *msg,uint16_t size,uint16_t *n) {
    observe_read();
    assert(tag.kind==NDEF_TYPE5 && p==ONE_TYPE5 && !memcmp(uid,tag.uid,8));
    reads++;
    if (ndef_size>size || short_read) return false;
    *n=ndef_size;
    memcpy(msg,buffer,ndef_size);
    return true;
}
static bool write_message(Presence p,const Octet uid[8],const Octet *msg,uint16_t n) {
    assert(tag.kind==NDEF_TYPE5 && p==ONE_TYPE5 && !memcmp(uid,tag.uid,8) && n==45);
    ndef_size=n; memcpy(buffer,msg,n); mutated();
    return !fail;
}
static void command(Octet op,uint16_t id,Octet option) {
    if (op==BEGIN_WRITE) ++session;
    Octet msg[]={1,op,0,0,(Octet)(session>>8),(Octet)session,(Octet)(id>>8),(Octet)id,option};
    assert(board_command(msg,sizeof msg,now,true));
}
static void tick(unsigned delta,bool down,Phase phase) {
    board_tick(now+=delta,true,down);
    board_status(status);
    assert(status[6]==phase);
}
static void finish(Result r) {
    assert(status[7]==r);
    if (status[6]==COPY_FAILED) command(EXIT_WRITE,0,0);
    tick(1300,false,PLAY);
    assert(!exclusive && board_enable_nfc(now,true,true));
}
static void clear(void) {
    memset(buffer,0xa7,sizeof buffer);
    ndef_size=0;
    memset(buffer,0,tag.kind==NDEF_TYPE5?45:12);
}
static void arm(uint16_t id,uint16_t previous,bool blank) {
    command(BEGIN_WRITE,id,(Octet)slot);
    tick(8,false,REVIEW);
    assert((status[14]&1)==blank && status[12]*256+status[13]==previous);
    command(PREVIEW_SEEN,previous,blank?1:2);
    tick(8,false,READY); tick(10,true,READY); tick(100,false,WRITE);
}
static void reject(void) {
    unsigned before=writes;
    command(BEGIN_WRITE,21211,(Octet)slot);
    tick(8,false,COPY_FAILED);
    finish(REJECTED);
    assert(writes==before);
}
/* One process per update. P is the last pre-write read, R the read
 * after invalidation and S the SLIX-S page permission request. */
static void stop_at(char point,unsigned steps) {
    if (point=='S') tag.uid[5]=2;
    clear();
    writes=0; cut=0; update=true;
    arm(21211,0,true);
    unsigned expected=0;
    if (point=='P' || point=='R' || point=='S') {
        if (point=='R') {
            assert(steps>1);
            tick(10,false,WRITE);
            expected=1;
        }
        stop_read=true;
    } else {
        expected=cut=(unsigned)(point-'0');
        assert(cut>0 && cut<=steps);
        for (unsigned i=1;i<cut;i++) tick(10,false,WRITE);
    }
    tick(10,false,RESULT);
    assert(stopping && !board_nfc_stopped() && writes==expected);
    assert(status[7]==(expected ? UNVERIFIED : CANCELED));
    assert(!board_tick(++now,true,false) && board_nfc_stopped() && !exclusive);
    assert(!board_enable_nfc(now,true,true) && !board_sticker_id(&tag));
    board_status(status);
    assert(!status[1] && !status[15] && writes==expected);
}
int main(int argc,char **argv) {
    assert(argc==3);
    char mode=argv[2][0];
    const Field compact={DEDICATED_V,{1,2,3,4,16,3,4,0xe0},32,true,8};
    const Field ndef={NDEF_TYPE5,{1,2,3,4,5,6,2,0xe0},45,true,8};
    const Field iltm={ILTM_USER,{1,2,3,4,5,6},64,true,6};
    Field target=mode=='V'?compact:mode=='M'?iltm:ndef;
    unsigned steps=mode=='V'?4:mode=='M'?7:1;
    BoardIO driver={0xffff,known,inventory,exchange,read_message,write_message,
                    control,light,current,read_words,write_word};
    model_install(&driver,false);
    assert(board_init_slrc610(&driver));
    assert(board_enable_nfc(0,true,true));
    board_status(status);
    assert(status[1]==(CAP_V|WRITE_V|CAP_TYPE5|WRITE_TYPE5) && status[15]==63);
    BoardSlot scan[INV_SLOTS]={0};
    scan[0].tags=(InventorySlot){1,INV_A};
    assert(!board_observe(scan,1,2));
    scan[0].tags=(InventorySlot){1,INV_MODE3};
    assert(board_observe(scan,3,4));
    now=5;
    catalog[21211]=true;
    if (argv[2][1]) {
        tag=target;
        stop_at(argv[2][1],steps);
        return 0;
    }
    Kind banned[]={ORIGINAL,OTHER,ILT,LEGACY_EPC,NDEF_TYPE2,NDEF_CLASSIC_1K};
    for (unsigned i=0;i<sizeof banned/sizeof banned[0];i++) {
        tag=target; tag.kind=banned[i];
        if (tag.kind==NDEF_TYPE2) tag=(Field){NDEF_TYPE2,{4,1,2,3,4,5,6},144,true,7};
        if (tag.kind==NDEF_CLASSIC_1K) tag=(Field){NDEF_CLASSIC_1K,{5,4,3,2},64,true,4};
        reject();
        assert(!board_sticker_id(&tag));
    }
    tag=target; tag.uid_length--; reject();
    tag=target; tag.capacity=11; reject();
    tag=target; tag.writable=false; reject();
    tag=target; collide=true; reject(); collide=false;
    assert(!writes && !reads);
    clear();
    short_read=true; reject(); short_read=false;
    if (mode=='V') {
        locked=true; reject(); locked=false;
        tag.uid[5]=2;
        for (page_protected=1;page_protected<=3;++page_protected) reject();
        page_protected=0;
        tag=target;
        buffer[0]=0xe1; reject();
        buffer[0]=0xe2; reject();
    }
    if (mode=='N') { ndef_size=315; reject(); ndef_size=46; reject(); }
    clear();
    FILE *f=fopen(argv[1],"rb");
    assert(f);
    uint16_t previous=0;
    for (unsigned i=0;i<440*SLOTS;i++) {
        if (i && i%440==0) rewind(f);
        Octet record[318];
        assert(fread(record,1,sizeof record,f)==sizeof record);
        uint16_t id=(uint16_t)(record[0]*256u+record[1]);
        catalog[id]=true;
        slot=(i+i/440)%SLOTS;
        if (mode=='V') tag.uid[5]=(Octet)(1+(i/440)%3);
        arm(id,previous,i==0);
        unsigned count=writes;
        for (unsigned j=1;j<=steps;j++) tick(10,false,j==steps?VERIFY:WRITE);
        tick(10,false,RESULT); finish(VERIFIED);
        assert(writes==count+steps && board_sticker_id(&tag)==id);
        assert(board_begin_play(now,true,true));
        GameScan request=board_game_open();
        Octet resolved[8];
        assert(board_game_resolve(request,&tag,resolved));
        assert(!memcmp(resolved,record,2));
        for (unsigned j=0;j<6;++j) assert(resolved[j+2]==tag.uid[mode=='M'?j:5-j]);
        board_game_end(request);
        assert(writes==count+steps && board_enable_nfc(now,true,true));
        unsigned length=mode=='N'?45:12;
        assert(!memcmp(buffer,record+(mode=='N'?8:41),length));
        for (unsigned j=length;j<sizeof buffer;j++) assert(buffer[j]==0xa7);
        buffer[0]^=1; assert(!board_sticker_id(&tag)); buffer[0]^=1;
        previous=id;
    }
    fclose(f);
    if (mode=='V') {
        locked=true;
        assert(board_sticker_id(&tag)==previous);
        reject();
        locked=false;
    }
    if (mode!='N') {
        unsigned initial=writes;
        arm(previous==21211 ? 45134 : 21211,previous,false);
        ignore_write=true;
        tick(10,false,WRITE);
        tick(10,false,COPY_FAILED);
        finish(UNVERIFIED);
        ignore_write=false;
        assert(writes==initial+1 && board_sticker_id(&tag)==previous);
    }
    clear();
    unsigned count=writes;
    arm(21211,0,true); tag.uid[0]^=1;
    tick(10,false,COPY_FAILED); finish(REJECTED); tag=target;
    arm(21211,0,true); buffer[3]=7; ndef_size=4;
    tick(10,false,COPY_FAILED); finish(REJECTED);
    assert(writes==count);
    arm(21211,0,false); fail=true;
    tick(10,false,COPY_FAILED); finish(UNVERIFIED); fail=false;
    for (unsigned k=1;k<=steps;k++) {
        clear();
        writes=0; cut=k;
        arm(21211,0,true);
        for (unsigned j=1;j<=k;j++) tick(10,false,j==k?RESULT:WRITE);
        finish(UNVERIFIED);
        assert(writes==k && board_sticker_id(&tag)==(k==steps?21211:0));
    }
    stop_at('1',steps);
    printf("SLRC610 host %s: 440 IDs x 5 slots, untouched tail, %u disconnects, tag changes and update passed.\n",
           mode=='V'?"compact V":mode=='M'?"ILT-M user":"Type 5 NDEF",steps);
    return 0;
}
