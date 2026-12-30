package com.hasbro.dropmix.preservation;

import android.app.Activity;
import android.bluetooth.*;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import java.nio.ByteBuffer;
import java.util.UUID;

/** One foreground writer client. Only the optional Golden characteristic
 * accepts commands. Factory game, OTA and inventory characteristics stay read-only here. */
final class BoardWriter extends BluetoothGattCallback {
    enum Step { READY, SCAN, INFO, WAIT, CHECK, CONFIRM, WRITE, VERIFY, RETRY, DONE, ERROR }
    interface Screen { void show(Step step, String message, int previous); }

    static final UUID CONTROL = UUID.fromString("01a2c08d-2e29-7da6-ad8f-a55ebc367212");
    private static final String OTA_SUFFIX = "-d102-11e1-9b23-00025b00a5a5";
    private static final UUID UPDATER = UUID.fromString("00001016"+OTA_SUFFIX);
    private static final UUID[] APP_FIELDS = {
        UUID.fromString("00001011"+OTA_SUFFIX), UUID.fromString("00001013"+OTA_SUFFIX),
        UUID.fromString("00001014"+OTA_SUFFIX), UUID.fromString("00001018"+OTA_SUFFIX)
    };
    private static final int SLOT=2; // Center, zero based.
    private static final int READ=-1, BEGIN=1, CONTACT=2, PREVIEW=3, EXIT=4;
    private static final int PLAY=0, PLACE=1, REVIEW=2, ARMED=3, WRITING=4, VERIFY=5, RESULT=6, COPY_FAILED=7;
    private static final String LOST="Board communication failed. Check the card before reuse.";
    private static final String UNSUPPORTED="Board writing requires Golden firmware with NFC writing enabled. Factory PR03 has no writer.";
    private static final String INVALID="Unexpected board response. Check the card before reuse.";
    private final Screen screen;
    private final int printed;
    private final Handler main=new Handler(Looper.getMainLooper());
    private BluetoothGatt link;
    private BluetoothGattCharacteristic control;
    private int pending, previous, profile, caps, phase=PLAY;
    private long session, lastContact, started;
    private boolean discovering, opened, preview, accepted, blank, closing, closed;
    private boolean retrying;
    private byte[] failure;
    private volatile boolean stale;
    private final Runnable poll=this::pump;
    private final Runnable timeout=() -> stop(LOST);

    BoardWriter(int printed, Screen screen) {
        if (printed<=0 || printed>65535) throw new IllegalArgumentException();
        this.printed=printed;
        this.screen=screen;
    }

    void start(Activity a) {
        if (closing || link!=null) return;
        screen.show(Step.SCAN,"Checking the connected board for a Golden writer.",0);
        if (closing) return;
        try {
            BluetoothDevice device=BoardCheck.connectedBoard(a);
            if (device==null) { stop("Connect exactly one DropMix board in the game first."); return; }
            link=device.connectGatt(a.getApplicationContext(),false,this);
            if (link==null) { stop(LOST); return; }
            main.postDelayed(timeout,9000);
        } catch (SecurityException e) { stop("Bluetooth access is unavailable. Check Android permissions."); }
        catch (RuntimeException e) { stop(LOST); }
    }

    private void event(BluetoothGatt g,Runnable task) {
        main.post(() -> {
            if (closed || link!=g) return;
            if (stale) { failLink(); return; }
            try { task.run(); }
            catch (RuntimeException e) { operationFailed(); }
        });
    }

    @Override public void onServiceChanged(BluetoothGatt g) {
        // The old value handle could now address an unrelated attribute.
        // Never send EXIT across a changed service database.
        stale=true;
        main.post(() -> { if (!closed) failLink(); });
    }

    private static boolean updaterPresent(BluetoothGatt g) {
        BluetoothGattService app=g.getService(UPDATER);
        if (app==null || !UPDATER.equals(app.getUuid())) return false;
        for (UUID field:APP_FIELDS) {
            BluetoothGattCharacteristic c=app.getCharacteristic(field);
            if (c==null || c.getService()!=app || !field.equals(c.getUuid())) return false;
        }
        return true;
    }

    @Override public void onConnectionStateChange(BluetoothGatt g,int status,int state) {
        event(g,() -> {
            if (status!=BluetoothGatt.GATT_SUCCESS || state!=BluetoothProfile.STATE_CONNECTED) {
                failLink();
            } else if (!closing && !discovering) {
                discovering=true;
                if (!g.discoverServices()) stop(LOST);
            }
        });
    }

    @Override public void onServicesDiscovered(BluetoothGatt g,int status) {
        event(g,() -> {
            if (closing || !discovering || control!=null) return;
            if (status!=BluetoothGatt.GATT_SUCCESS || g.getService(BoardCheck.GAME)==null) {
                stop("A normal DropMix game connection is required."); return;
            }
            if (g.getService(BoardCheck.LOADER)!=null || !updaterPresent(g)) {
                stop("Couldn’t confirm the normal firmware updater. Reconnect the board before writing."); return;
            }
            BluetoothGattService s=g.getService(BoardCheck.SERVICE);
            BluetoothGattCharacteristic c=s==null ? null : s.getCharacteristic(CONTROL);
            int required=BluetoothGattCharacteristic.PROPERTY_READ|BluetoothGattCharacteristic.PROPERTY_WRITE;
            if (c==null || (c.getProperties()&required)!=required || !CONTROL.equals(c.getUuid())
                    || c.getService()!=s || !BoardCheck.SERVICE.equals(s.getUuid())) {
                stop(UNSUPPORTED); return;
            }
            control=c;
            read();
        });
    }

    private void watch(int operation) {
        pending=operation;
        main.removeCallbacks(timeout);
        if (!closing) main.postDelayed(timeout,2200);
    }

    private void read() {
        if (closing || pending!=0) return;
        if (stale) { failLink(); return; }
        watch(READ);
        if (!link.readCharacteristic(control)) operationFailed();
    }

    private void send(int op) {
        if (closed || pending!=0 || (closing && op!=EXIT)) return;
        if (stale) { failLink(); return; }
        int value=op==BEGIN ? printed : op==PREVIEW ? previous : 0;
        int option=op==BEGIN ? SLOT : op==PREVIEW ? (blank ? 1 : 2) : 0;
        byte[] bytes=ByteBuffer.allocate(9).put((byte)1).put((byte)op)
                .putInt((int)session).putShort((short)value).put((byte)option).array();
        watch(op);
        boolean sent;
        if (Build.VERSION.SDK_INT>=33) {
            sent=link.writeCharacteristic(control,bytes,BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT)==0;
        } else {
            control.setWriteType(BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT);
            sent=control.setValue(bytes) && link.writeCharacteristic(control);
        }
        if (!sent) operationFailed();
    }

    @Override public void onCharacteristicWrite(BluetoothGatt g,BluetoothGattCharacteristic c,int status) {
        event(g,() -> {
            if (pending<=0 || c!=control) return;
            int op=pending;
            if (op==BEGIN && status==BluetoothGatt.GATT_WRITE_NOT_PERMITTED && !closing) {
                pending=0;
                stop("The board declined to start. Leave only the target in the center, wait for a new scan and try again.");
                return;
            }
            if (status!=BluetoothGatt.GATT_SUCCESS) { operationFailed(); return; }
            watch(0);
            if (op==BEGIN) opened=true;
            if (op==EXIT) {
                if (closing || !retrying) { release(); return; }
                // Wait for the terminal cue and a new game scan. The next
                // BEGIN still needs the board's normal admission checks.
                opened=preview=accepted=blank=false;
                previous=profile=0;
                phase=PLAY;
                failure=null;
                main.removeCallbacks(timeout);
                main.postDelayed(() -> event(g,this::read),1600);
                return;
            }
            if (closing) { cancelWhenFree(); return; }
            if (op==PREVIEW) accepted=true;
            lastContact=SystemClock.elapsedRealtime();
            if (op==BEGIN) started=lastContact;
            read();
        });
    }

    @Override public void onCharacteristicRead(BluetoothGatt g,BluetoothGattCharacteristic c,int status) {
        onCharacteristicRead(g,c,c.getValue(),status);
    }

    @Override public void onCharacteristicRead(BluetoothGatt g,BluetoothGattCharacteristic c,
                                                byte[] value,int status) {
        byte[] copy=value!=null && value.length==16 ? value.clone() : null;
        event(g,() -> {
            if (pending!=READ || c!=control) return;
            if (status!=BluetoothGatt.GATT_SUCCESS) { operationFailed(); return; }
            watch(0);
            if (closing) { cancelWhenFree(); return; }
            if (copy==null || !status(copy)) { stop(INVALID); return; }
            if (opened && !closing && pending==0) {
                main.removeCallbacks(poll);
                main.postDelayed(poll,retrying || (phase!=COPY_FAILED && preview && !accepted) ? 0 : 220);
            }
        });
    }

    private static int pair(int kind) {
        switch (kind) {
            case 1: return 5;       // Raw SLIX2
            case 5: return 0xc0;    // SDK Type 5
            case 6: return 0x300;   // Dedicated compact NFC-V
            case 7: return 0xc00;   // ILT-M User bank
            case 8: return 0x3000;  // Direct mapped Type 5
            default: return 0;
        }
    }

    private boolean status(byte[] packet) {
        ByteBuffer b=ByteBuffer.wrap(packet);
        if (b.get()!=1) return false;
        int available=(b.get()&255)|((packet[15]&255)<<8);
        long id=b.getInt()&0xffffffffL;
        int next=b.get()&255, result=b.get()&255, slot=b.get()&255, kind=b.get()&255;
        int card=b.getShort()&65535, old=b.getShort()&65535, flags=b.get()&255;
        if (next>COPY_FAILED || result>4 || flags>3 || (available&~0x3fc5)!=0) return false;
        if (!opened) {
            if (next!=PLAY) { stop("The board is busy. Finish the current session first."); return true; }
            if (slot!=255 || kind!=0 || card!=0 || old!=0 || flags!=0 || id==0xffffffffL) return false;
            boolean writable=false;
            for (int k=1;k<=8;k++) {
                int p=pair(k);
                if (p!=0 && (available&p)==p) writable=true;
            }
            if (!writable) { stop(UNSUPPORTED); return true; }
            if (retrying && (id!=session || available!=caps)) return false;
            retrying=false;
            caps=available;
            session=id+1;
            send(BEGIN);
            return true;
        }
        if (available!=caps || id!=session || card!=printed || slot!=SLOT || next==PLAY ||
                (next<phase && next!=RESULT) || (next<RESULT && result!=0)) return false;
        if (next==COPY_FAILED || (next==RESULT && result!=4)) {
            if (result==0 || (next==COPY_FAILED && result!=2 && result!=3)) return false;
            String reason=(flags&2)!=0
                    ? "Copy unverified. The card may have changed. Check it before reuse."
                    : result==3 ? "Verification failed. No write was attempted."
                    : result==2 ? "Copy failed before writing. The board could not confirm a single writable card."
                    : "Board session canceled.";
            if (next==COPY_FAILED) {
                if (failure!=null) return java.util.Arrays.equals(packet,failure);
                failure=packet;
                phase=next;
                screen.show(Step.RETRY,reason+" The board is waiting. Retry with one card or exit.",0);
            } else {
                opened=false;
                stop(reason);
            }
            return true;
        }
        if (failure!=null) return false;
        boolean empty=(flags&1)!=0;
        if (next==PLACE) {
            if (kind!=0 || flags!=0 || old!=0) return false;
        } else {
            int p=pair(kind);
            if (p==0 || (available&p)!=p || (empty && old!=0)) return false;
            if (phase<REVIEW) {
                if (next!=REVIEW) return false;
                previous=old; profile=kind; blank=empty;
            }
            if (old!=previous || kind!=profile || blank!=empty ||
                (next<WRITING && (flags&2)!=0) || (next>REVIEW && !accepted)) return false;
        }
        if (next==phase) return true;
        phase=next;
        switch (next) {
            case PLACE:
                screen.show(Step.WAIT,"Place one card in the pulsing blue center slot. Clear the other four slots.",0);
                break;
            case REVIEW:
                if (blank) {
                    screen.show(Step.CHECK,"The center card is empty. Keep it in place.",0);
                    preview=true;
                } else {
                    screen.show(Step.CONFIRM,"Replace the target’s existing data? This can make the previous contents unusable. "
                            +"After confirming here, press the physical DropMix button to write.",previous);
                }
                break;
            case ARMED:
                screen.show(Step.WAIT,(blank ? "Steady blue" : "Pulsing amber")
                        +" in the center. Press and release the DropMix button to write. Hold for two seconds to cancel.",previous);
                break;
            case WRITING:
                screen.show(Step.WRITE,"Writing in the center slot. Keep the card still.",previous);
                break;
            case VERIFY:
                screen.show(Step.VERIFY,"The board is checking the saved card. Leave the card in place.",previous);
                break;
            case RESULT:
                if (result!=4 || ((flags&2)==0 && previous!=printed)) return false;
                opened=false;
                release();
                screen.show(Step.DONE,"Board verified this card. Remove it after the green flashes.",previous);
                break;
            default: return false;
        }
        return true;
    }

    // The UI can acknowledge a warning, never simulate the physical press.
    void confirmOverwrite() {
        if (closing || phase!=REVIEW || blank || preview) return;
        preview=true;
        screen.show(Step.CHECK,"Waiting for the board to arm the physical button.",previous);
        pump();
    }

    // End the old attempt first. Never reuse the preview, button press,
    // prior tag or session number, even when the selected print is unchanged.
    void retry() {
        if (closing || retrying || !opened || phase!=COPY_FAILED) return;
        retrying=true;
        screen.show(Step.SCAN,"Waiting for a fresh scan. Leave one card in the center.",0);
        pump();
    }

    private void pump() {
        if (closing || !opened || pending!=0) return;
        main.removeCallbacks(poll);
        long now=SystemClock.elapsedRealtime();
        try {
            if ((phase!=COPY_FAILED && now-started>=45000) || now-lastContact>=2800) stop("Board session expired. Check the card before reuse.");
            else if (retrying) send(EXIT);
            else if (phase!=COPY_FAILED && preview && !accepted) send(PREVIEW);
            else if (now-lastContact>=800) send(CONTACT);
            else read();
        } catch (RuntimeException e) { operationFailed(); }
    }

    private void stop(String reason) {
        if (closing) return;
        close();
        screen.show(Step.ERROR,reason,0);
    }

    private void operationFailed() {
        // ATT may reject an operation while the game's ACL is still live.
        // Try one EXIT for an acknowledged session. Never retry a failed EXIT.
        int op=pending;
        pending=0;
        if (!opened || op==EXIT) { failLink(); return; }
        if (closing) cancelWhenFree();
        else stop(LOST);
    }

    private void failLink() {
        boolean notify=!closing;
        release();
        if (notify) screen.show(Step.ERROR,stale ? BoardCheck.CHANGED+" Check the card before reuse." : LOST,0);
    }

    // Cancel only our acknowledged session. Let a pending operation return
    // first. A missing callback falls back to the board's local heartbeat limit.
    void close() {
        if (closing) return;
        closing=true;
        main.removeCallbacks(timeout);
        main.removeCallbacks(poll);
        if (closed || (!opened && pending!=BEGIN)) { release(); return; }
        main.postDelayed(this::release,1000);
        cancelWhenFree();
    }

    private void cancelWhenFree() {
        if (pending!=0 || closed) return;
        try {
            if (opened && control!=null) send(EXIT);
            else release();
        } catch (RuntimeException e) { release(); }
    }

    private void release() {
        if (closed) return;
        closed=closing=true;
        main.removeCallbacksAndMessages(null);
        BluetoothGatt g=link;
        link=null;
        if (g!=null) try { g.close(); } catch (RuntimeException ignored) { }
    }
}
