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
} Mail;
enum { IDLE, ANYWAY, PROMPT, TRANSFER, VERIFY, COMPLETE, UNCERTAIN, FAILED };
enum { STOCK=1, CUSTOM, ACCEPT, CONFIRM, CANCEL, RESET };

/* Process-private BSS. Neither a board ID nor a pointer goes into the file.
 * The first four words are also accessed by the event stubs. */
typedef struct {
    U link, revisionLink, finalReply, loadingCustom;
    U phase, session, selected, startLink, finalLink, sawFinal, previous, count;
    unsigned short peer[64];
    U length;
} Runtime;
_Static_assert(sizeof(Runtime) <= 256 && sizeof(Mail) <= 248, "layout");

INLINE int same(Runtime *s, String *id) {
    if (!id || id->length <= 0 || (U)id->length != s->length) return 0;
    for (U i=0; i<s->length; i++) if (id->value[i]!=s->peer[i]) return 0;
    return 1;
}

INLINE U load(Addr base, Runtime *s, int custom) {
    void *image = RUN(void *,0x1a586f8,0x18dedd0,0); /* FirmwareImage.I */
    if (!image) return 0;
    /* The normal parser clears the record list and the merged-settings flag.
     * The TextAsset override exists only inside this synchronous read. */
    s->loadingCustom = custom;
    RUN(void,0x1a57ec4,0x18de3f4,image);
    s->loadingCustom = 0;
    return RUN(U,0x1a562c8,0x18dc240,image);
}

INLINE void clear(Runtime *s) {
    for (U i=0; i<s->length; i++) s->peer[i]=0;
    s->length = s->selected = s->sawFinal = s->finalReply = s->count = 0;
    s->phase = IDLE;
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
    U req = __atomic_load_n(&m->request,__ATOMIC_ACQUIRE);
    U cmd = req != m->reply && m->attempt==s->session ? m->action : 0;
    int ready = fresh && display && state==1 && !CANVAS;
    int start = cmd==STOCK || cmd==CUSTOM;
    if (start && s->phase==IDLE && m->open && ready && m->connection==s->link &&
        (cmd==STOCK || m->size==305427)) {
        s->session++;
        s->startLink = s->link;
        s->length = id->length;
        for (U i=0; i<s->length; i++) s->peer[i]=id->value[i];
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
                s->finalReply=s->sawFinal=0;
                RUN(void,0x11a26fc,0xe7ac98,display); /* Confirm -> BeginUpdate */
            }
        }
    } else if (s->phase==TRANSFER || s->phase==VERIFY) {
        if (state==15) {
            if (s->previous!=15) s->finalLink=s->link;
            s->sawFinal=1;
            s->phase=VERIFY;
        } else if (state>=4 && state<=14) {
            /* A returning loader may restart the official transfer. */
            s->phase=TRANSFER;
            s->sawFinal=s->finalReply=0;
        } else if (state==16 || (state==1 && !s->sawFinal)) {
            s->phase=FAILED;
        } else if (state==1 && s->sawFinal) {
            if (fresh && s->link!=s->finalLink)
                s->phase = same(s,id) && s->finalReply ? COMPLETE : UNCERTAIN;
            else if (cmd==RESET) s->phase=UNCERTAIN;
        }
        if (s->phase>=COMPLETE) {
            if (s->selected==CUSTOM) load(base,s,0);
            if (display && CANVAS==3) RUN(void,0x11a272c,0xe7accc,display);
        }
    } else if (s->phase>=COMPLETE && (cmd==RESET || !m->open)) {
        clear(s);
    }

    s->previous=STATE;
    m->sequence++;
    __atomic_thread_fence(__ATOMIC_RELEASE);
    m->phase=s->phase;
    m->session=s->session;
    m->link=s->link;
    m->state=STATE;
    m->ready=ready && s->phase==IDLE;
    m->sent=STATE==14 ? COUNTER : s->sawFinal ? s->count : 0;
    m->total=s->count;
    m->received=s->finalReply;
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
