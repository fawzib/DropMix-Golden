/* In-memory GATT peer for the real Android callback test. Standard input
 * carries ATT values and simulated time. No host Bluetooth or tag access. */
#include "../firmware/csr_runtime.h"
#include "../firmware/csr_boot.h"
#include <panic.h>
#include <timer.h>
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "reader_model.h"

static BoardPeer owner={7,7,true,true,0};
static Field field={MAPPED_V4,{1,2,3,4,5,6,2,0xe0},256,true,8};
static Octet mem[256]={0xe1,0x40,31,1,3,0,0xfe};
static uint32_t now=1;
static bool exclusive, down, occupied=true;
static unsigned writes;
static Color light;

enum BootCase { CLEAN, APP_PANIC, FW_FAULT, BOTH_FAULTS, BAD_APP, BAD_FW,
                MISSING_APP, MISSING_FW, EARLY_UPDATE, LATE_FAULT };
static enum BootCase scenario;
static unsigned app_reads, fw_reads;

sys_status PanicReadAppPanic(uint16 *app) {
    assert(++app_reads==1);
    if (scenario!=MISSING_APP) *app=scenario==APP_PANIC || scenario==BOTH_FAULTS ? 1 : PANIC_NONE;
    return scenario==BAD_APP ? gatt_status_read_not_permitted : sys_status_success;
}

sys_status PanicReadFwFault(uint16 *fault) {
    assert(++fw_reads==1);
    if (scenario!=MISSING_FW) *fault=scenario==FW_FAULT || scenario==BOTH_FAULTS ? 2 : 0;
    return scenario==BAD_FW ? gatt_status_read_not_permitted : sys_status_success;
}

enum { INVENTORY_HANDLE=GOLDEN_PR03_LAST_HANDLE+3, WRITER_HANDLE=INVENTORY_HANDLE+2,
       READ_FLAGS=ATT_ACCESS_READ|ATT_ACCESS_PERMISSION,
       WRITE_FLAGS=ATT_ACCESS_WRITE|ATT_ACCESS_PERMISSION|ATT_ACCESS_WRITE_COMPLETE };
static const GATT_ACCESS_IND_T *request;
static unsigned replies,reply_length;
static sys_status result;
static uint8 reply[STATUS_BYTES];

/* Model the CSR 1 MHz counter and single reserved one-shot timer. */
static uint64_t micros;
static timer_callback_arg callback;
static timer_id active, serial;
static unsigned until, created, deleted, samples;
static bool exhaust, revoke_during_sample, expire_in_response, update_during_release;
static unsigned releases;

uint32 TimeGet48(uint16 *upper) {
    *upper=(uint16)(micros>>32);
    return (uint32)micros;
}
timer_id TimerCreate(uint32 delay,bool relative,timer_callback_arg call) {
    assert((!request || replies==1) && delay==20000 && relative && call && !active);
    if (exhaust) return TIMER_INVALID;
    until=20;
    callback=call;
    if (++serial==TIMER_INVALID) ++serial;
    active=serial;
    ++created;
    return active;
}
void TimerDelete(timer_id id) {
    assert(active && active==id);
    active=TIMER_INVALID;
    ++deleted;
}
static bool button(bool *level) {
    assert(!request && !active && exclusive);
    ++samples;
    *level=down;
    if (revoke_during_sample) {
        assert(!golden_csr_quiesce());
        assert(!board_nfc_stopped() && exclusive);
    }
    return owner.owner_connected && owner.updater_ready;
}
static void clock_test(void) {
    const uint32_t low[]={0,1,295,296,703,704,999,1000,UINT32_MAX-1,UINT32_MAX};
    for (unsigned long hi=0; hi<=65535; ++hi) {
        for (unsigned i=0;i<sizeof low/sizeof low[0];i++) {
            micros=((uint64_t)hi<<32)+low[i];
            assert(golden_csr_now()==(uint32_t)(micros/1000));
        }
    }
    /* Begin just before the low word of the hardware clock rolls over. */
    micros=UINT64_C(4294917000);
    now=golden_csr_now();
}

void GattAccessRsp(uint16 cid,uint16 handle,sys_status rc,uint16 n,uint8 *p) {
    assert(request && !replies && cid==request->cid && handle==request->handle);
    assert(n<=STATUS_BYTES && !!p==!!n && (!n || rc==sys_status_success));
    replies++;
    result=rc;
    reply_length=n;
    if (n) memcpy(reply,p,n);
    if (expire_in_response) {
        timer_id fired=active;
        active=TIMER_INVALID;
        assert(fired!=TIMER_INVALID);
        callback(fired);
    }
}
static bool dispatch(uint16 cid,uint16 handle,uint16 flags,uint16 offset,uint8 *p,uint16 n) {
    LM_EVENT_T event={.prim_access_ind={.event={GATT_ACCESS_IND},
                      .cid=cid,.handle=handle,.flags=flags,.offset=offset,.size_value=n,.value=p}};
    request=&event.prim_access_ind;
    replies=reply_length=0;
    bool handled=golden_csr_handles_lm(GATT_ACCESS_IND,&event,&owner);
    request=NULL;
    assert(handled==(handle==INVENTORY_HANDLE || handle==WRITER_HANDLE));
    assert(replies==(handled && (flags & (ATT_ACCESS_PERMISSION|ATT_ACCESS_WRITE_COMPLETE))));
    if (!replies || result!=sys_status_success) return false;
    assert(reply_length==(flags==READ_FLAGS ? (handle==WRITER_HANDLE ? STATUS_BYTES : INV_LENGTH) : 0));
    return true;
}

static bool current(uint32_t *ms) {
    *ms=golden_csr_now();
    assert(*ms==now);
    return owner.owner_connected;
}
static bool inventory(Field slots[SLOTS]) {
    assert(exclusive);
    for (unsigned i=0;i<SLOTS;i++) slots[i].kind=NO_TAG;
    if (occupied) slots[2]=field;
    return true;
}
static void control(bool active) {
    assert(exclusive!=active);
    exclusive=active;
    if (!active) {
        ++releases;
        light=GOLDEN_OFF;
        if (update_during_release) assert(!golden_csr_quiesce());
    }
}
static void illuminate(Octet slot,Cue cue,Octet ring) {
    assert(exclusive && slot==2 && ring==cue.level/2);
    light=cue.color;
}
static unsigned air(const Octet *p,unsigned n,Octet *r,unsigned cap) {
    assert(occupied && n>=3);
    if (p[1]==1 || p[1]==0x2b) return model_info_v(&field,p,n,r,cap);
    assert(n>=11 && !memcmp(field.uid,p+2,8) && p[10]<=12);
    unsigned offset=4*p[10];
    r[0]=0;
    if (p[1]==0x20) {
        assert(p[0]==0x62 && n==11 && cap>=6);
        r[1]=0;
        memcpy(r+2,mem+offset,4);
        return 6;
    }
    assert(p[0]==0x22 && p[1]==0x21 && n==15 && p[10]>0);
    assert(exclusive && !down && owner.owner_connected && owner.updater_ready);
    memcpy(mem+offset,p+11,4);
    ++writes;
    return 1;
}
static void advance(unsigned ms,bool pressed) {
    down=pressed;
    do {
        unsigned delta=active && until<ms ? until : ms;
        micros+=(uint64_t)delta*1000;
        now+=delta;
        ms-=delta;
        assert(now==golden_csr_now());
        if (active) {
            assert(golden_csr_consumes_button(down));
            until-=delta;
            if (!until) {
                timer_id fired=active;
                active=TIMER_INVALID;
                callback(fired);
            }
        } else {
            assert(!board_writer_active());
            (void)golden_csr_consumes_button(down);
        }
    } while (ms);
}

static void invalid(void) {
    Octet msg[]={1,BEGIN_WRITE,0,0,0,1,0x52,0xdb,2},status[STATUS_BYTES];
    BoardPeer other=owner,lost=owner,boot=owner;
    other.connection=8; lost.owner_connected=false; boot.updater_ready=false;
    /* Neither a stock value nor a service, descriptor or characteristic
     * declaration can deliver a Golden request to the controller. */
    for (uint16 h=1;h<WRITER_HANDLE;h++) {
        if (h==INVENTORY_HANDLE) continue;
        assert(!dispatch(7,h,WRITE_FLAGS,0,msg,9));
        assert(!dispatch(7,h,READ_FLAGS,0,NULL,0));
    }
    assert(!dispatch(7,INVENTORY_HANDLE,WRITE_FLAGS,0,msg,9));
    assert(!dispatch(7,INVENTORY_HANDLE,READ_FLAGS,0,NULL,0));
    assert(!dispatch(8,WRITER_HANDLE,READ_FLAGS,0,NULL,0));
    assert(!dispatch(8,WRITER_HANDLE,WRITE_FLAGS,0,msg,9));
    assert(!dispatch(7,WRITER_HANDLE,WRITE_FLAGS,1,msg,9));
    assert(!dispatch(7,WRITER_HANDLE,WRITE_FLAGS,0,msg,8));
    assert(!dispatch(7,WRITER_HANDLE,WRITE_FLAGS,0,NULL,9));
    assert(!dispatch(7,WRITER_HANDLE,ATT_ACCESS_WRITE,0,msg,9));
    assert(!dispatch(7,WRITER_HANDLE,ATT_ACCESS_WRITE|ATT_ACCESS_PERMISSION,0,msg,9));
    assert(!dispatch(7,WRITER_HANDLE,ATT_ACCESS_WRITE_COMPLETE,0,msg,9));
    assert(!dispatch(7,WRITER_HANDLE,WRITE_FLAGS|ATT_ACCESS_READ,0,msg,9));
    assert(dispatch(7,WRITER_HANDLE,READ_FLAGS,0,NULL,0) && reply[15]==48);
    assert(!board_writer_read(&other,0,status) && !board_writer_read(&owner,1,status));
    assert(!board_writer_write(&other,0,true,msg,9,now));
    assert(!board_writer_write(&boot,0,true,msg,9,now));
    assert(!board_writer_write(&lost,0,true,msg,9,now));
    assert(!board_writer_write(&owner,1,true,msg,9,now));
    assert(!board_writer_write(&owner,0,false,msg,9,now));
    assert(!board_writer_write(&owner,0,true,msg,8,now));
    msg[5]=2;
    assert(!board_writer_write(&owner,0,true,msg,9,now));
    msg[5]=1; msg[6]=msg[7]=0;
    assert(!board_writer_write(&owner,0,true,msg,9,now));
    assert(board_writer_read(&owner,0,status) && status[15]==48);
    board_status(status);
    assert(!status[1] && !status[15] && !hw.transfers && !exclusive);
}

static uint16_t native_reader(uint16_t *context) {
    ++*context;
    return 0x1234;
}

static bool startup(const BoardIO *platform) {
    uint16_t visits=0;
    assert(!golden_csr_run_reader(&visits,native_reader) && !visits);
    bool normal=scenario==CLEAN || scenario==EARLY_UPDATE || scenario==LATE_FAULT;
    assert(!golden_csr_recovery_boot(3,true,true));
    assert(!golden_csr_recovery_boot(0,true,false));
    assert(golden_csr_reader_allowed(now)==normal);
    assert(!golden_csr_recovery_boot(0,true,true));
    assert(!golden_csr_run_reader(NULL,native_reader));
    assert(!golden_csr_run_reader(&visits,NULL));
    assert(golden_csr_run_reader(&visits,native_reader)==(normal ? 0x1234 : 0));
    assert(visits==(normal ? 1 : 0));
    assert(!golden_csr_start(NULL,false,false,now));
    assert(app_reads==1 && fw_reads==1);
    assert(!golden_csr_start(platform,true,false,now));
    assert(!golden_csr_start(platform,false,true,now));
    assert(golden_csr_reader_allowed(now)==normal);
    assert(!board_slrc610_ready() && !board_begin_play(now,true,true));
    assert(!board_writer_bind(owner.game_owner,now));
    assert(!hw.transfers && !exclusive && !writes);
    if (scenario==EARLY_UPDATE) board_prepare_update(now);
    if (scenario==CLEAN || scenario==LATE_FAULT) {
        assert(golden_csr_start(platform,true,true,now));
        assert(golden_csr_start(platform,true,true,now));
        assert(board_slrc610_ready() && !hw.transfers && !exclusive && !writes);
        if (scenario==CLEAN) return true;
        assert(board_begin_play(now,true,true));
        board_reader_fault(now);
    }
    /* Native code may subsequently clear its logs. Re-entering application
     * initialization or reconnecting must leave the extension disabled. */
    scenario=CLEAN;
    assert(!golden_csr_reader_allowed(now));
    assert(!golden_csr_run_reader(&visits,native_reader) && visits==(normal ? 1 : 0));
    assert(!golden_csr_start(platform,true,true,now));
    assert(!board_init_slrc610(platform) && !board_slrc610_ready());
    assert(!board_writer_bind(owner.game_owner,now));
    assert(!board_begin_play(now,true,true) && !board_enable_nfc(now,true,true));
    assert(!dispatch(7,WRITER_HANDLE,READ_FLAGS,0,NULL,0));
    assert(!dispatch(7,INVENTORY_HANDLE,READ_FLAGS,0,NULL,0));
    assert(!board_game_open() && !board_sticker_id(&field));
    board_disconnected(now);
    assert(!golden_csr_start(platform,true,true,now));
    board_prepare_update(now);
    assert(!board_tick(++now,true,true));
    assert(board_nfc_stopped() && !hw.transfers && !writes && !exclusive);
    assert(!golden_csr_reader_allowed(now));
    assert(!golden_csr_start(platform,true,true,now));
    assert(app_reads==1 && fw_reads==1);
    return false;
}

int main(int argc, char **argv) {
    clock_test();
    const uint16 last=GOLDEN_PR03_LAST_HANDLE;
    assert(last==56 && INVENTORY_HANDLE==59 && WRITER_HANDLE==61);
    for (uint16 h=0;h<last;h++)
        assert(!golden_csr_install(h,INVENTORY_HANDLE,WRITER_HANDLE,button));
    assert(!golden_csr_install(47,53,56,button)); /* would overlap OTA values */
    assert(!golden_csr_install(last,56,61,button));
    assert(!golden_csr_install(last,58,61,button));
    assert(!golden_csr_install(last,61,59,button));
    assert(!golden_csr_install(last,59,59,button));
    assert(!golden_csr_install(last,59,60,button));
    assert(!golden_csr_install(57,59,61,button));
    assert(!golden_csr_install(65534,1,3,button));
    assert(!golden_csr_install(last,65535,1,button));
    assert(!golden_csr_install(last,59,61,NULL));
    assert(golden_csr_install(last,INVENTORY_HANDLE,WRITER_HANDLE,button));
    assert(!golden_csr_install(last,INVENTORY_HANDLE,WRITER_HANDLE,button));
    assert(!created && !active);
    if (argc==2) {
        assert(!argv[1][1]);
        if (argv[1][0]>='1' && argv[1][0]<='9')
            scenario=(enum BootCase)(argv[1][0]-'0');
    } else assert(argc==1);
    BoardIO platform={.capabilities=CAP_V4|WRITE_V4,.current=current,.inventory=inventory,
                      .light=illuminate,.exclusive=control,.exchange_v=air};
    model_install(&platform,true);
    if (argc==2 && (argv[1][0]=='H' || argv[1][0]=='K' || argv[1][0]=='Z')) {
        uint16_t visits=0;
        uint16_t reason=argv[1][0]=='Z' ? 4 : (argv[1][0]=='K');
        assert(golden_csr_recovery_boot(reason,true,true));
        assert(board_reader_blocked() && !golden_csr_reader_allowed(now));
        assert(!golden_csr_start(&platform,true,true,now));
        assert(!golden_csr_run_reader(&visits,native_reader) && !visits);
        assert(!board_writer_bind(owner.game_owner,now));
        assert(!board_begin_play(now,true,true) && !board_enable_nfc(now,true,true));
        board_disconnected(++now);
        assert(golden_csr_recovery_boot(3,false,false));
        assert(!golden_csr_start(&platform,true,true,now));
        board_prepare_update(++now);
        assert(!board_tick(++now,true,true) && board_nfc_stopped());
        assert(!hw.transfers && !exclusive && !writes && !created && !samples);
        assert(!app_reads && !fw_reads);
        return 0;
    }
    if (!startup(&platform)) return argc==2 ? 0 : 2;
    owner.generation=board_writer_bind(owner.game_owner,now);
    assert(owner.generation);
    invalid();
    assert(board_begin_play(now,true,true));
    assert(dispatch(7,INVENTORY_HANDLE,READ_FLAGS,0,NULL,0));
    assert(!dispatch(8,INVENTORY_HANDLE,READ_FLAGS,0,NULL,0));
    assert(!created && !active && !samples);
    if (argc==2) {
        char mode=argv[1][0];
        assert(strchr("FRUSWPNQTLDCB",mode));
        Octet begin[]={1,BEGIN_WRITE,0,0,0,1,0x52,0xdb,2};
        exhaust=mode=='F';
        if (mode=='W') {
            micros=UINT64_C(4294967283000);
            now=golden_csr_now();
        }
        assert(dispatch(7,WRITER_HANDLE,WRITE_FLAGS,0,begin,9));
        if (mode!='F') {
            assert(active && exclusive && created==1 && !hw.transfers && !samples);
            timer_id id=active;
            callback((timer_id)(id+1));
            assert(active==id && !samples);
            if (mode=='T' || mode=='L' || mode=='D' || mode=='C' || mode=='B') {
                Octet preview[]={1,PREVIEW_SEEN,0,0,0,1,0,0,1};
                Octet status[STATUS_BYTES];
                advance(20,false);
                assert(dispatch(7,WRITER_HANDLE,WRITE_FLAGS,0,preview,9));
                advance(20,false);
                advance(100,true);
                assert(!writes);
                if (mode=='T') {
                    advance(20,false);
                    assert(!writes);
                    exhaust=true;
                    advance(20,false);
                    assert(writes==1 && !exclusive && !active);
                    board_status(status);
                    assert(status[6]==PLAY && status[7]==UNVERIFIED);
                    advance(5000,false);
                    assert(writes==1 && !active);
                } else {
                    if (mode=='L') owner.owner_connected=false;
                    else {
                        lm_event_code code=mode=='B' ? LM_EV_DISCONNECT_COMPLETE :
                                           mode=='D' ? GATT_DISCONNECT_IND : GATT_DISCONNECT_CFM;
                        LM_EVENT_T event={.event={code}};
                        BoardPeer stale=owner;
                        stale.generation--;
                        assert(!golden_csr_handles_lm(code,NULL,&owner));
                        assert(!golden_csr_handles_lm(GATT_ACCESS_IND,&event,&owner));
                        if (mode=='B') {
                            event.disconnect_complete.data.handle=0x123;
                            event.disconnect_complete.data.status=1;
                            assert(!golden_csr_handles_lm(code,&event,&owner));
                            event.disconnect_complete.data.status=0;
                            assert(!golden_csr_handles_lm(code,&event,NULL));
                            BoardPeer other=owner;
                            other.connection=8;
                            assert(!golden_csr_handles_lm(code,&event,&other));
                        } else {
                            if (mode=='D') event.prim_disconnect_ind.cid=8;
                            else event.prim_disconnect_cfm.cid=8;
                            assert(!golden_csr_handles_lm(code,&event,&owner));
                            if (mode=='D') event.prim_disconnect_ind.cid=7;
                            else event.prim_disconnect_cfm.cid=7;
                        }
                        assert(!golden_csr_handles_lm(code,&event,&stale));
                        assert(dispatch(7,WRITER_HANDLE,READ_FLAGS,0,NULL,0));
                        /* A stale true button sampler must never continue a
                         * write after the actual owner disconnect event. */
                        assert(!golden_csr_handles_lm(code,&event,&owner));
                        assert(!dispatch(7,WRITER_HANDLE,READ_FLAGS,0,NULL,0));
                    }
                    advance(20,false);
                    board_status(status);
                    assert(!writes && status[6]==RESULT && status[7]==CANCELED);
                    advance(1300,false);
                    assert(!exclusive && !active && board_slrc610_ready());
                    assert(golden_csr_quiesce());
                }
            } else if (mode=='P') {
                board_prepare_update(now);
                assert(golden_csr_consumes_button(true));
                active=TIMER_INVALID;
                callback(id);
                assert(!samples && !active && exclusive && !hw.transfers);
                assert(golden_csr_quiesce() && !deleted);
            } else if (mode=='N') {
                expire_in_response=true;
                assert(dispatch(7,WRITER_HANDLE,READ_FLAGS,0,NULL,0));
                expire_in_response=false;
                assert(!samples && !hw.transfers && active && created==2);
                assert(golden_csr_quiesce() && deleted==1);
            } else if (mode=='U' || mode=='Q') {
                update_during_release=mode=='Q';
                assert(golden_csr_quiesce() && deleted==1);
                callback(id);
                assert(!samples && !hw.transfers);
            } else {
                exhaust=mode=='R';
                revoke_during_sample=mode=='S';
                advance(20,false);
                assert(samples==1);
                if (mode=='S') {
                    assert(!active && !hw.transfers);
                    assert(golden_csr_quiesce());
                }
                if (mode=='W') {
                    assert(active && now==7);
                    advance(3000,false);
                    advance(1300,false);
                    assert(!active && !exclusive && board_slrc610_ready());
                    assert(golden_csr_quiesce());
                }
            }
        }
        if (mode=='F' || mode=='R' || mode=='T') {
            Field original={.kind=ORIGINAL};
            assert(!board_nfc_stopped() && !board_slrc610_ready());
            assert(board_game_card(&original,45134)==45134);
            if (mode!='T') {
                assert(golden_csr_consumes_button(true));
                assert(golden_csr_consumes_button(false));
            }
            assert(!golden_csr_consumes_button(true));
            assert(!board_begin_play(now,true,true) && !board_writer_bind(owner.game_owner,now));
            assert(!dispatch(7,WRITER_HANDLE,READ_FLAGS,0,NULL,0));
            assert(golden_csr_quiesce());
        }
        assert(writes==(unsigned)(mode=='T') && !active && !exclusive && board_nfc_stopped() && releases==1);
        assert(!board_begin_play(now,true,true) && golden_csr_quiesce());
        return 0;
    }
    char line[80];
    while (fgets(line,sizeof line,stdin)) {
        if (line[0]=='R') {
            if (!dispatch(7,WRITER_HANDLE,READ_FLAGS,0,NULL,0)) puts("-");
            else {
                for (unsigned i=0;i<STATUS_BYTES;i++) printf("%02x",(unsigned)reply[i]);
                putchar('\n');
            }
        } else if (line[0]=='W') {
            Octet p[COMMAND_BYTES];
            for (unsigned i=0;i<COMMAND_BYTES;i++) {
                unsigned b;
                assert(sscanf(line+1+2*i,"%2x",&b)==1);
                p[i]=(Octet)b;
            }
            BoardPeer other=owner;
            other.connection=other.game_owner=8;
            if (exclusive) assert(!board_writer_write(&other,0,true,p,sizeof p,now));
            bool ok=dispatch(7,WRITER_HANDLE,WRITE_FLAGS,0,p,COMMAND_BYTES);
            if (ok && p[1]==BEGIN_WRITE)
                assert(!board_writer_write(&owner,0,true,p,sizeof p,now));
            puts(ok ? "ok" : "-");
        } else if (line[0]=='T') {
            unsigned ms,button;
            assert(sscanf(line+1,"%u %u",&ms,&button)==2 && ms<=60000);
            advance(ms,button!=0);
            puts("ok");
        } else if (line[0]=='Q') {
            Octet status[STATUS_BYTES];
            board_status(status);
            unsigned played=occupied ? board_game_card(&field,0) : 0;
            printf("%u %u %u %u %u %u %u\n",played,writes,(unsigned)exclusive,
                   (unsigned)status[6],(unsigned)status[7],(unsigned)light,(unsigned)status[15]);
        } else if (line[0]=='C') {
            occupied=line[1]=='1';
            puts("ok");
        } else if (line[0]=='D') {
            owner.owner_connected=false;
            board_disconnected(now);
            puts("ok");
        } else if (line[0]=='G' || line[0]=='O') {
            BoardPeer stale=owner;
            Octet status[STATUS_BYTES];
            unsigned prior=writes;
            assert(board_writer_read(&owner,0,status) && status[6]==READY);
            advance(80,true);
            assert(!golden_csr_start(&platform,line[0]!='G',line[0]!='O',now));
            assert(!board_slrc610_ready() && !board_writer_bind(owner.game_owner,now));
            assert(!board_enable_nfc(now,true,true) && !board_begin_play(now,true,true));
            assert(!board_writer_read(&stale,0,status));
            advance(20,false);
            assert(golden_csr_start(&platform,true,true,now));
            assert(!board_writer_read(&stale,0,status));
            owner.generation=board_writer_bind(owner.game_owner,now);
            assert(owner.generation>stale.generation && !board_begin_play(now,true,true));
            advance(1300,false);
            assert(!exclusive && writes==prior && board_begin_play(now,true,true));
            assert(!board_writer_read(&stale,0,status));
            puts("ok");
        } else if (line[0]=='H') {
            BoardPeer stale=owner;
            Octet status[STATUS_BYTES];
            assert(board_writer_read(&owner,0,status) && status[6]==READY);
            owner.generation=board_writer_bind(owner.game_owner,now);
            assert(owner.generation>stale.generation);
            assert(!board_writer_read(&stale,0,status));
            advance(80,true); advance(20,false);
            assert(!board_begin_play(now,true,true));
            advance(1300,false);
            assert(board_begin_play(now,true,true));
            Octet begin[]={1,BEGIN_WRITE,0,0,0,0,0x52,0xdb,2};
            board_status(status);
            memcpy(begin+2,status+2,4);
            ++begin[5];
            assert(!board_writer_write(&stale,0,true,begin,9,now) && !exclusive);
            puts("ok");
        } else if (line[0]=='B') {
            owner.owner_connected=true;
            owner.generation=board_writer_bind(owner.game_owner,now);
            assert(owner.generation && board_begin_play(now,true,true));
            puts("ok");
        } else if (line[0]=='U') {
            board_prepare_update(now);
            assert(golden_csr_quiesce() && !active);
            assert(board_nfc_stopped() && !exclusive && !board_enable_nfc(now,true,true));
            assert(!golden_csr_start(&platform,true,true,now));
            puts("ok");
        } else return 2;
        fflush(stdout);
    }
    return 0;
}
