/* DropMix Android v21. Called on Unity's thread from BluetoothBoardReader.LateUpdate.
 * No radio or loader implementation here. The game owns the whole OTA session.
 * Compiled into board.tsv by firmware_menu.py, without a C runtime. */
typedef unsigned int U;
typedef unsigned char Byte;
typedef __UINTPTR_TYPE__ Addr;
typedef struct { Addr type, monitor; int length; unsigned short value[]; } String;

#if __SIZEOF_POINTER__ == 8
#define ABI(a,b) (a)
#else
#define ABI(a,b) (b)
#endif
#define FIELD(t, p, offset) (*(t *)((Byte *)(p) + (offset)))
#define FN(t, a, b) ((t (*)(void *, Addr, Addr))(base + ABI(a, b)))
#define RUN(t, a, b, obj) FN(t, a, b)(obj, 0, 0)
#define STATE FIELD(U, ota, ABI(24,12))
#define CANVAS FIELD(U, display, ABI(48,24))
#define COUNTER FIELD(U, ota, ABI(64,40))
#define INLINE static inline __attribute__((always_inline))

/* Shared only with Firmware.java. Separate producer for each side.
 * Command arguments remain unchanged until their sequence is consumed. */
typedef struct {
    U open, request, action, connection, attempt, size;
    U sequence, reply, phase, link, session, state, ready, sent, total, received;
    Byte version[48], customVersion[4];
    U wrongPeer, refresh, recovery;
} Mail;
enum { IDLE, ANYWAY, PROMPT, TRANSFER, VERIFY, COMPLETE, UNCERTAIN, FAILED };
enum { STOCK=1, CUSTOM, ACCEPT, CONFIRM, CANCEL, RESET };
enum { NORMAL, CHECK_ONLY, RETRY_PENDING, RETRY_ACTIVE, RETRY_FAILED };

/* Process-private BSS. Neither a board ID nor a pointer goes into the file.
 * The first five words are also accessed by the event stubs. */
typedef struct {
    U link, revisionLink, finalReply, loadingCustom, issued;
    U phase, session, selected, startLink, finalLink, sawFinal, count;
    unsigned short peer[64];
    U length, handoff, wrongPeer, refreshed, retries;
    U recovery, checkedLink, settings, refusedLink;
} Runtime;
_Static_assert(sizeof(Runtime) <= 256 && sizeof(Mail) <= 128 /* Firmware.OVERLAY follows */, "layout");

INLINE int same(Runtime *s, String *id) {
    if (!id || id->length <= 0 || (U)id->length != s->length) return 0;
    for (U i=0; i<s->length; i++) if (id->value[i]!=s->peer[i]) return 0;
    return 1;
}

INLINE void remember(Runtime *s, String *id) {
    s->length = id->length;
    for (U i=0; i<s->length; i++) s->peer[i]=id->value[i];
}

INLINE U load(Addr base, Runtime *s, int custom) {
    void *image = RUN(void *,0x1a586f8,0x18dedd0,0); /* FirmwareImage.I */
    if (!image) return 0;
    /* Keep every parser read on the confirmed source, including loader retries.
     * A terminal return to the application releases the Custom override. */
    s->loadingCustom = custom;
    RUN(void,0x1a57ec4,0x18de3f4,image);
    return RUN(U,0x1a562c8,0x18dc240,image);
}

INLINE void clear(Runtime *s) {
    for (U i=0; i<s->length; i++) s->peer[i]=0;
    s->length = s->selected = s->sawFinal = s->finalReply = s->count = 0;
    s->handoff = s->wrongPeer = 0;
    s->issued = s->recovery = s->checkedLink = s->settings = s->refusedLink = 0;
    s->phase = IDLE;
}

/* The first packet can be outstanding with COUNTER still zero. A selector,
 * loader command or preflight error is not a firmware packet. */
INLINE void interrupted(Runtime *s) {
    if (s->phase!=TRANSFER || s->recovery==RETRY_PENDING) return;
    s->recovery = s->recovery==RETRY_ACTIVE ? RETRY_FAILED :
                  s->issued ? RETRY_PENDING : CHECK_ONLY;
    s->phase = VERIFY;
    s->revisionLink=s->checkedLink=s->retries=0;
}

INLINE void retry(Runtime *s) {
    s->phase=TRANSFER;
    s->recovery=RETRY_ACTIVE;
    s->issued=s->sawFinal=s->finalReply=s->wrongPeer=s->retries=0;
}

/* The tablet can report the paired game name throughout loader discovery.
 * After Unity's DropMix-name and RSSI checks, allow service discovery on
 * the confirmed peer only. Leave the scan record and service tests intact.
 * The original decision rejects exactly (reconnecting && !namedOTA). */
U menu_scan(U flags, String *id, Runtime *s) {
    if (s->phase==VERIFY) {
        if (!same(s,id)) return 0x100;
        if ((flags & 0xff) && (s->recovery==CHECK_ONLY || s->recovery==RETRY_FAILED ||
                               (s->sawFinal && s->finalReply))) return 0x100;
        return 0;
    }
    if (!(flags & 0xff00) || s->phase!=TRANSFER || !s->handoff) return flags;
    return same(s,id) ? 0 : 0x100;
}

/* Observe the game's state setter as well as LateUpdate. A complete
 * disconnect/reconnect or timeout -> idle can happen between two frames.
 * Idle loader discovery alone must never authorize the default PR03 image. */
U menu_state(void *ota, U next, Runtime *s) {
    String *id=FIELD(String *,ota,ABI(72,44));
    int loader=next>=10 && next<=14;
    if (s->phase!=TRANSFER && s->phase!=VERIFY) {
        /* The original Settings screen has a separate confirmation. Scope
         * it to the board present at BeginUpdate, never to a later scan. */
        if (s->phase==IDLE && next==4 && STATE==3 && !s->loadingCustom &&
                id && id->length>0 && id->length<=64) {
            remember(s,id);
            s->settings=1;
        } else if (s->settings && (next==1 || next==15 || next==16)) clear(s);
        if (loader && (!s->settings || !same(s,id))) return 16;
        return next;
    }
    if (STATE==14 && COUNTER) s->issued=1;
    if (next==16 || (next==1 && STATE>=4 && STATE<=14)) interrupted(s);
    if (next>=7 && next<=14) s->handoff=1;
    if (loader) {
        /* Idle discovery can select any nearby loader. A menu confirmation
         * covers only the original board. Use the game's abort path before I/O. */
        if (!same(s,id)) {
            interrupted(s);
            s->wrongPeer=1;
            return 16;
        }
        if (!s->selected || s->loadingCustom!=(s->selected==CUSTOM)) return 16;
        if (s->phase==VERIFY) {
            if (next!=10 || !(s->recovery==RETRY_PENDING ||
                    (s->sawFinal && !s->finalReply && s->recovery==NORMAL))) {
                s->refusedLink=s->link;
                return 16;
            }
            retry(s);
        }
        s->wrongPeer=s->sawFinal=s->finalReply=0;
        s->phase=TRANSFER;
    } else if (next==15) {
        s->finalLink=s->link;
        s->sawFinal=1;
        s->phase=VERIFY;
    }
    return next;
}

/* The stock flag was computed against the Unity asset. Compare the selected
 * Custom revision through the same C3410 comparison, without modifying the
 * game's asset or storing an extra managed pointer. */
INLINE int custom_newer(Addr base, String *current, volatile Mail *m) {
    struct { Addr type, monitor; int length; unsigned short value[18]; } target;
    if (current->length < 17) return 0;
    target.length = 18;
    for (U i=0; i<14; i++) target.value[i]=current->value[i];
    for (U i=0; i<4; i++) target.value[14+i]=m->customVersion[i];
    return FN(int,0x1a55f64,0x18dbe24)(0,(Addr)current,(Addr)&target);
}

void poll_menu(void *reader, Addr base, volatile Mail *m, Runtime *s) {
    if (!m->open && !s->phase && m->request == m->reply) return;
    void *ota = RUN(void *,0x1a8029c,0x190ecec,0);
    if (!ota) return;
    /* The same FirmwareUpdateDisplay singleton used by the state-3 handler. */
    void *type = FIELD(void *,base,ABI(0x2cb5d90,0x27c3ab8));
    void **statics = type ? FIELD(void **,type,ABI(0xa0,0x50)) : 0;
    void *display = statics ? *statics : 0;
    String *id = FIELD(String *,ota,ABI(72,44));
    String *revision = FIELD(String *,reader,ABI(0x158,0xec));
    U state = STATE;
    int live = id && id->length>0 && id->length<=64 && s->link &&
        RUN(int,0x1a77a00,0x190469c,ota) &&
        RUN(int,0x16dd3c4,0x14bfcd0,reader);
    int fresh = live && s->revisionLink==s->link && revision &&
        revision->length>0 && revision->length<48;
    if (s->phase==TRANSFER && (state==16 || state==1)) {
        interrupted(s);
        fresh=0;
    }
    if (s->phase==VERIFY && state==1 && live) {
        s->wrongPeer=!same(s,id);
        /* An early failure can leave the original link alive. The preflight
         * revision must never count as the recovery read. */
        if (!s->wrongPeer && !fresh && s->checkedLink!=s->link) {
            s->checkedLink=s->link;
            FIELD(Byte,reader,ABI(0x154,0xe8))=1;
        }
    }
    if (s->refusedLink && s->refusedLink==s->link && !live && same(s,id) &&
            (state==1 || state==16)) {
        s->refusedLink=0;
        RUN(void,0x16de680,0x14c1498,reader); /* Disconnect(false) */
    }
    /* LateUpdate consumes this one-shot flag through its normal 180A/2A26
     * read queue. Only the decoded reply hook may make the version fresh. */
    if (m->open && s->refreshed!=m->refresh && (!live || state==1 || s->phase!=IDLE)) {
        s->refreshed=m->refresh;
        if (s->phase==IDLE) s->retries=0;
        if (live && state==1 && s->phase==IDLE) {
            s->revisionLink=0;
            FIELD(Byte,reader,ABI(0x154,0xe8))=1;
            fresh=0;
        }
    }
    /* During loader handoff (9) and DownloadComplete (15), wait for the old
     * peer to clear. If the disconnect scan hit cooldown, resume it like Home
     * without resetting the updater's timeout or starting a second link. */
    int connection = 0;
    if (m->open && !live && ((s->phase==IDLE && state==1) ||
            (s->phase==TRANSFER && state==9 && !id) ||
            (s->phase==VERIFY && (state==1 || (state==15 && !id))))) {
        if (RUN(int,0x16eca2c,0x14d3054,reader)) { /* IsConnectionFailed */
            /* The loader owns its BLE session until handoff finishes. */
            if (s->phase!=TRANSFER && s->retries<2) {
                RUN(void,0x16ee468,0x14d4ef8,reader); /* ReconnectAfterFailure */
                if (!RUN(int,0x16eca2c,0x14d3054,reader)) s->retries++;
            }
        } else if (FIELD(Byte,reader,ABI(0xe8,0x90))) { /* ConnectToFoundDevice pending */
            connection = 4;
        } else if (!id || !id->length) {
            if (!RUN(int,0x16de7a8,0x14c15f4,reader) && /* IsScanning includes cooldown */
                    RUN(int,0x141ee80,0x117e594,0)) /* HasBluetoothPermission */
                RUN(void,0x16e662c,0x14cb520,reader); /* Scan */
            if (FIELD(Byte,reader,ABI(0x138,0xcc))) {
                /* HasFoundDevice stays true for one second even below the
                 * signal threshold. Don't ask the user to wake a visible board. */
                String *found=FIELD(String *,reader,ABI(0x118,0xb8));
                connection = found && (s->phase==IDLE || same(s,found)) &&
                    RUN(int,0x16de7c8,0x14c1620,reader) ? 5 : 3;
            }
        }
    }
    U req = __atomic_load_n(&m->request,__ATOMIC_ACQUIRE);
    U cmd = req != m->reply && m->attempt==s->session ? m->action : 0;
    int ready = fresh && display && state==1 && !CANVAS;
    int start = cmd==STOCK || cmd==CUSTOM;
    if (start && s->phase==IDLE && m->open && ready && m->connection==s->link &&
        (cmd==STOCK || m->size==305427)) {
        s->session++;
        s->retries=0;
        s->startLink = s->link;
        remember(s,id);
        s->selected = cmd;
        Byte *newer = &FIELD(Byte,ota,ABI(0x61,0x39));
        Byte stockNewer = *newer;
        if (cmd==CUSTOM ? custom_newer(base,revision,m) : stockNewer) {
            s->phase = PROMPT;
            *newer = 1;
            RUN(void,0x1a7f6bc,0x190dedc,ota); /* ShowUpdatePrompt */
            *newer = stockNewer;
        } else {
            /* Present Update Anyway in Android. Its affirmative delegate is
             * invoked below, without opening a second Unity popup. */
            s->phase = ANYWAY;
        }
    } else if (s->phase==ANYWAY || s->phase==PROMPT) {
        int prompt = s->phase==PROMPT;
        int valid = fresh && same(s,id) && s->link==s->startLink && display &&
                    state==(prompt ? 3u : 1u) && CANVAS==(prompt ? 1u : 0u);
        if (!valid || cmd==CANCEL || !m->open) {
            if (prompt && state==3 && display && CANVAS==1)
                RUN(void,0x11a272c,0xe7accc,display); /* Dismiss(false) */
            if (!valid) s->phase=FAILED;
            else clear(s);
        } else if (!prompt && cmd==ACCEPT) {
            s->phase = PROMPT;
            RUN(void,0x1a80e3c,0x190faf8,ota); /* Update Anyway callback */
        } else if (prompt && cmd==CONFIRM) {
            s->count = load(base,s,s->selected==CUSTOM);
            if (s->count!=1909) {
                load(base,s,0);
                RUN(void,0x11a272c,0xe7accc,display);
                s->phase=FAILED;
            } else {
                s->phase=TRANSFER;
                s->finalReply=s->sawFinal=s->issued=s->checkedLink=s->recovery=0;
                RUN(void,0x11a26fc,0xe7ac98,display); /* Confirm -> BeginUpdate */
            }
        }
    } else if (s->phase==TRANSFER || s->phase==VERIFY) {
        if (state==15) {
            if (!s->sawFinal) s->finalLink=s->link;
            s->sawFinal=1;
            s->phase=VERIFY;
        } else if (state>=4 && state<=14 && s->phase==TRANSFER) {
            if (state>=7) s->handoff=1;
            s->sawFinal=s->finalReply=0;
        } else if (state==1 && fresh && same(s,id)) {
            if (s->sawFinal && s->link!=s->finalLink) {
                s->phase = s->finalReply ? COMPLETE : UNCERTAIN;
            } else if (s->recovery==CHECK_ONLY || s->recovery==RETRY_FAILED) {
                s->phase=UNCERTAIN;
            } else if (s->recovery==RETRY_PENDING && m->open && display) {
                /* Back in the game instead of the loader. Repeat the original
                 * preflight once, with the already confirmed image and peer. */
                if (CANVAS==2 || CANVAS==3)
                    FN(void,0x11a272c,0xe7accc)(display,1,0);
                if (!CANVAS && s->loadingCustom==(s->selected==CUSTOM) &&
                        (s->selected==STOCK || (s->selected==CUSTOM && m->size==305427))) {
                    retry(s);
                    if (load(base,s,s->selected==CUSTOM)==1909) {
                        RUN(void,0x1a80e3c,0x190faf8,ota);
                        if (STATE==3 && CANVAS==1)
                            RUN(void,0x11a26fc,0xe7ac98,display);
                        else interrupted(s);
                    } else interrupted(s);
                } else s->recovery=RETRY_FAILED;
            }
        }
        if (s->phase>=COMPLETE) {
            /* Restore the game's in-memory parser only. A later write still
             * requires a new confirmation, including after a process restart. */
            if (s->selected==CUSTOM) load(base,s,0);
            if (display && (CANVAS==2 || CANVAS==3))
                FN(void,0x11a272c,0xe7accc)(display,1,0);
        }
    } else if (s->phase>=COMPLETE && (cmd==RESET || !m->open)) {
        clear(s);
    }

    m->sequence++;
    __atomic_thread_fence(__ATOMIC_RELEASE);
    m->phase=s->phase;
    m->session=s->session;
    m->link=s->link;
    m->state=STATE;
    m->ready=connection ? connection : live && !fresh && (s->phase==IDLE || s->phase==VERIFY)
        ? 2 : ready && s->phase==IDLE;
    m->sent=STATE==14 ? COUNTER : s->sawFinal ? s->count : 0;
    m->total=s->count;
    m->received=s->finalReply;
    m->wrongPeer=s->wrongPeer;
    m->recovery=s->recovery;
    U length=0;
    if (fresh && (s->phase==IDLE || same(s,id))) {
        while (length<(U)revision->length) {
            unsigned short ch=revision->value[length];
            if (ch<32 || ch>126) { length=0; break; }
            m->version[length++]=ch;
        }
    }
    m->version[length]=0;
    m->reply=req;
    __atomic_store_n(&m->sequence,m->sequence+1,__ATOMIC_RELEASE);
}
