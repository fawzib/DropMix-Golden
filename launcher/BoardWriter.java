package com.hasbro.dropmix.preservation;

import android.app.Activity;
import android.bluetooth.*;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import java.nio.ByteBuffer;
import java.util.UUID;

/** One foreground client. DG commands require a live firmware revision read.
 * The original experimental Golden service keeps its own protocol. */
final class BoardWriter extends BluetoothGattCallback {
    enum Step { READY, SCAN, INFO, WAIT, CHECK, CONFIRM, WRITE, VERIFY, RETRY, DONE, ERROR }
    interface Screen { void show(Step step, String message, int previous); }

    static final UUID CONTROL = UUID.fromString("01a2c08d-2e29-7da6-ad8f-a55ebc367212");
    static final UUID INFO = UUID.fromString("0000180a-0000-1000-8000-00805f9b34fb");
    private static final UUID REVISION = UUID.fromString("00002a26-0000-1000-8000-00805f9b34fb");
    private static final UUID COMMAND = UUID.fromString("0002cfd4-2730-4bb8-b160-502596e4c2fe");
    private static final UUID LIGHTS = UUID.fromString("0006cfd4-2730-4bb8-b160-502596e4c2fe");
    private static final int READ_WRITE=BluetoothGattCharacteristic.PROPERTY_READ|BluetoothGattCharacteristic.PROPERTY_WRITE;
    private static final int COMMIT=5;
    private boolean dg, automatic, reviewing, detected, legacy;
    boolean dual;
    private int mode;
    private BluetoothDevice gameDevice;

    // One panel, one Unity connection. Only a subsequent mode check can
    // consume an unconfirmed exit, after the panel has released its GATT.
    static abstract class Cleanup {
        long token=-1;
        boolean released, checked;
        abstract boolean current(BluetoothDevice device);
    }
    Cleanup cleanup;
    private int initialProbesLeft=3;
    private BluetoothGattCharacteristic lights;
    private int cue;
    private static final int SLOT_DIM_BLUE=0xff001144;
    private static final int LIGHT=6;
    static final int SLOT_BLUE=0xff44aaff, SLOT_MINT=0xff55eedd, SLOT_AMBER=0xffffbb44;
    private final boolean checkOnly;
    private static final String OTA_SUFFIX = "-d102-11e1-9b23-00025b00a5a5";
    private static final UUID UPDATER = UUID.fromString("00001016"+OTA_SUFFIX);
    private static final UUID[] APP_FIELDS = {
        UUID.fromString("00001011"+OTA_SUFFIX), UUID.fromString("00001013"+OTA_SUFFIX),
        UUID.fromString("00001014"+OTA_SUFFIX), UUID.fromString("00001018"+OTA_SUFFIX)
    };
    private static final int SLOT=2; // Center, zero based.
    private static final int READ=-1, BEGIN=1, CONTACT=2, PREVIEW=3, EXIT=4;
    private static final int PLAY=0, PLACE=1, REVIEW=2, ARMED=3, WRITING=4, VERIFY=5, RESULT=6, COPY_FAILED=7;
    private static final String LOST="Bluetooth contact lost. Reconnect the board in Golden, then reopen Clone Card.";
    private static final String UNSUPPORTED="This board has no Golden NFC reader. Connect a board running the custom firmware in Swaps → Firmware.";
    private static final String INVALID="The board returned an invalid NFC report. Reconnect and check the bundled custom firmware.";
    private final Screen screen;
    private static final java.util.concurrent.atomic.AtomicInteger clients=new java.util.concurrent.atomic.AtomicInteger();
    private final AppLog log=AppLog.session;
    // A closing panel can still receive Bluetooth callbacks after the next one opens.
    // Use local counters, never a device address, tag ID or session token.
    private final int client=log==null ? 0 : clients.incrementAndGet();
    private volatile int probe;

    void trace(String event) {
        if (log!=null) log.record("board="+client+" probe="+probe+" "+event);
    }

    private boolean rawRequested;
    private final int printed;
    private final Handler main=new Handler(Looper.getMainLooper());
    private BluetoothGatt link;
    private BluetoothGattCharacteristic control;
    private int pending, previous, caps, phase=PLAY;
    int profile, pc=-1, scanState;
    String modelCode="", epcHex="", epcText="";
    private long session, lastContact, started;
    private boolean discovering, opened, preview, accepted, blank, closing, closed;
    private boolean retrying;
    private byte[] failure;
    private volatile boolean stale;
    private final Runnable refresh=() -> {
        if (!closing && phase==PLAY && pending==0) {
            try { startProbe(); } catch (RuntimeException e) { operationFailed(); }
        }
    };
    private final Runnable poll=this::pump;
    private final Runnable timeout=() -> {
        if (log!=null) trace("ERROR timeout pending="+pending+" phase="+phase);
        stop(LOST);
    };

    BoardWriter(int printed, Screen screen) {
        if (printed<=0 || printed>65535) throw new IllegalArgumentException();
        this.printed=printed;
        this.screen=screen;
        checkOnly=false;
    }

    BoardWriter(Screen screen) {
        this.screen=screen;
        printed=0;
        checkOnly=true;
    }

    // Configure gameplay on the live connection without opening a tag session.
    void configure(Activity a, BluetoothDevice device, boolean extended) {
        gameDevice=device;
        mode=extended ? 9 : 8;
        start(a);
    }

    void detect(Activity a) {
        automatic=true;
        start(a);
    }

    void start(Activity a) {
        if (closing || link!=null) return;
        if (log!=null) trace(mode!=0 ? "Playback start mode="+mode : checkOnly ? "Reader check" : "Clone Card start slot=3");
        screen.show(Step.SCAN,"Checking the board connection and reader.",0);
        if (closing) return;
        try {
            BluetoothDevice device=BoardCheck.connectedBoard(a);
            if (device==null) { stop("Connect exactly one DropMix board in the game first."); return; }
            if (mode!=0 && !device.equals(gameDevice)) { stop(LOST); return; }
            if (cleanup!=null && !cleanup.current(device)) {
                if (mode==0) cleanup.released=true;
                cleanup=null;
            }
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
        if (log!=null) trace("Bluetooth state="+state+" status="+status);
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
                if (log!=null) trace("ERROR Bluetooth discovery status="+status);
                stop("A normal DropMix game connection is required."); return;
            }
            if (g.getService(BoardCheck.LOADER)!=null || !updaterPresent(g)) {
                stop("Couldn’t confirm the normal firmware updater. Reconnect the board before writing."); return;
            }
            BluetoothGattService s=g.getService(BoardCheck.SERVICE);
            BluetoothGattCharacteristic c=s==null ? null : s.getCharacteristic(CONTROL);
            if (s==null) {
                BluetoothGattService info=g.getService(INFO);
                control=info==null ? null : info.getCharacteristic(REVISION);
                if (control==null || control.getService()!=info || !REVISION.equals(control.getUuid())) {
                    stop(UNSUPPORTED); return;
                }
                read();
                return;
            }
            if (checkOnly || automatic || mode!=0) { stop(UNSUPPORTED); return; }
            if (c==null || (c.getProperties()&READ_WRITE)!=READ_WRITE || !CONTROL.equals(c.getUuid())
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
        long token=dg && op==BEGIN ? java.util.concurrent.ThreadLocalRandom.current().nextInt() & 0xffffffffL : session;
        if (dg) {
            if (checkOnly && op!=BEGIN && op!=EXIT) { stop(INVALID); return; }
            // Action 6 approves this review. Older boards ignore it and stay in REVIEW.
            int action=op==BEGIN ? (legacy ? 5 : 7) : op==PREVIEW ? 6 : op==COMMIT ? 3 : op==EXIT ? 4 : 0;
            if (action==0) { stop(INVALID); return; }
            // Only the approved Mode 3 write can request a raw failure reply.
            // Older DG builds ignore this field on COMMIT. Approval always uses the real print.
            rawRequested=op==COMMIT && phase==WRITING && profile>=3 && log!=null && log==AppLog.session;
            if (log!=null) trace("TX D8 action="+action+" "+(op==BEGIN ? "scan" : op==PREVIEW ? "approve"
                    : op==EXIT ? "exit" : phase==VERIFY ? "readback" : "commit request raw="+rawRequested));
            bytes=ByteBuffer.allocate(8).put((byte)0xd8).put((byte)action)
                    .putShort((short)(rawRequested ? 0 : printed)).putInt((int)token).array();
        }
        watch(op);
        // A locally rejected refresh leaves the previous review active.
        if (!write(control,bytes)) operationFailed();
        else if (dg && op==BEGIN) {
            if (cleanup!=null) cleanup.token=token;
            else session=token;
        }
    }

    private boolean write(BluetoothGattCharacteristic field,byte[] bytes) {
        if (Build.VERSION.SDK_INT>=33)
            return link.writeCharacteristic(field,bytes,BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT)==0;
        field.setWriteType(BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT);
        return field.setValue(bytes) && link.writeCharacteristic(field);
    }

    // Use the normal paired light frame once per transition. Never overlap GATT operations.
    private boolean light(int color) {
        if (lights==null || color==cue || stale) return false;
        byte[] frame=new byte[20];
        // Both sides of slot 3 use the illustration's RGB, four bits per channel.
        for (int i=SLOT*2;i<frame.length;i+=10) {
            frame[i]=(byte)(0x10 | ((color>>>20)&15));
            frame[i+1]=(byte)(((color>>>8)&0xf0) | ((color>>>4)&15));
        }
        if (log!=null) trace("TX light slot=3 color="+(color==SLOT_BLUE ? "blue" : color==SLOT_DIM_BLUE
                ? "dim blue" : color==SLOT_MINT ? "mint" : color==SLOT_AMBER ? "amber" : "off"));
        watch(LIGHT);
        if (!write(lights,frame)) {
            trace("ERROR light request rejected");
            pending=0;
            main.removeCallbacks(timeout);
            lights=null;
            return false;
        }
        cue=color;
        return true;
    }

    @Override public void onCharacteristicWrite(BluetoothGatt g,BluetoothGattCharacteristic c,int status) {
        event(g,() -> {
            if (log!=null) trace((status==BluetoothGatt.GATT_SUCCESS ? "" : "ERROR ")
                    +"Bluetooth write op="+pending+" status="+status);
            if (pending==LIGHT && c==lights) {
                watch(0);
                if (status!=BluetoothGatt.GATT_SUCCESS) lights=null;
                if (closing) cancelWhenFree();
                else if (phase==PLAY && detected) {
                    main.removeCallbacks(timeout);
                    if (reviewing) review();
                    else main.postDelayed(refresh,1000);
                } else read();
                return;
            }
            if (pending<=0 || c!=control) return;
            int op=pending;
            if (op==BEGIN && dg && cleanup!=null) {
                if (status==BluetoothGatt.GATT_SUCCESS) session=cleanup.token;
                else cleanup.token=opened ? session : -1;
            }
            if (op==BEGIN && status==BluetoothGatt.GATT_WRITE_NOT_PERMITTED && !closing) {
                pending=0;
                stop("The board declined to start. Leave only the target in the center, wait for a new scan and try again.");
                return;
            }
            if (status!=BluetoothGatt.GATT_SUCCESS) { operationFailed(); return; }
            watch(0);
            if (op==BEGIN) opened=true;
            if (op==EXIT) {
                if (cleanup!=null) cleanup.token=-1;
                if (mode!=0 && !closing) {
                    if (!cleanup.current(gameDevice)) { stop(LOST); return; }
                    trace("Previous panel exit acknowledged, retry playback once");
                    sendMode();
                    return;
                }
                if (closing || !retrying) { release(); return; }
                // Wait for the terminal cue and a new game scan. The next
                // BEGIN still needs the board's normal admission checks.
                opened=preview=accepted=blank=false;
                previous=profile=0;
                phase=PLAY;
                failure=null;
                if (dg) { startProbe(); return; }
                main.removeCallbacks(timeout);
                main.postDelayed(() -> event(g,this::read),1600);
                return;
            }
            if (closing) { cancelWhenFree(); return; }
            if (op==PREVIEW) accepted=true;
            lastContact=SystemClock.elapsedRealtime();
            if (op==BEGIN) started=lastContact;
            if (op==PREVIEW && light(SLOT_AMBER)) return;
            read();
        });
    }

    @Override public void onCharacteristicRead(BluetoothGatt g,BluetoothGattCharacteristic c,int status) {
        onCharacteristicRead(g,c,c.getValue(),status);
    }

    @Override public void onCharacteristicRead(BluetoothGatt g,BluetoothGattCharacteristic c,
                                                byte[] value,int status) {
        byte[] copy=value==null ? null : value.clone();
        event(g,() -> {
            if (pending!=READ || c!=control) return;
            if (status!=BluetoothGatt.GATT_SUCCESS) {
                if (log!=null) trace("ERROR Bluetooth read status="+status);
                operationFailed();
                return;
            }
            watch(0);
            if (closing) { cancelWhenFree(); return; }
            if (copy==null) { stop(INVALID); return; }
            if (REVISION.equals(c.getUuid())) {
                String rev=new String(copy,java.nio.charset.StandardCharsets.US_ASCII);
                if (log!=null) trace("Reported revision="+(rev.matches("(?i)C3410_CSR_GTR_(DG|PR)[0-9]+") ? rev : "unknown"));
                BluetoothGattService game=g.getService(BoardCheck.GAME);
                control=game==null ? null : game.getCharacteristic(COMMAND);
                if (!rev.matches("(?i)C3410_CSR_GTR_DG[0-9]+") || control==null ||
                        !COMMAND.equals(control.getUuid()) || control.getService()!=game ||
                        (control.getProperties()&READ_WRITE)!=READ_WRITE) {
                    stop(UNSUPPORTED); return;
                }
                if (automatic) {
                    BluetoothGattCharacteristic lamp=game.getCharacteristic(LIGHTS);
                    if (lamp!=null && lamp.getService()==game && LIGHTS.equals(lamp.getUuid()) &&
                            (lamp.getProperties()&BluetoothGattCharacteristic.PROPERTY_WRITE)!=0) lights=lamp;
                }
                dg=true;
                if (mode!=0) {
                    sendMode();
                    return;
                }
                if (log!=null) trace("Center light available="+(lights!=null));
                startProbe();
                return;
            }
            if (mode!=0) {
                // A longer reply can be a writer report containing private tag data.
                if (log!=null) trace("RX playback "+(copy.length==1
                        ? String.format(java.util.Locale.ROOT,"reply=%02X",copy[0]&255) : "length="+copy.length));
                if ((copy.length==9 || copy.length==19) && (copy[0]&255)==0xd8 &&
                        cleanup!=null && cleanup.released && cleanup.current(gameDevice) &&
                        (ByteBuffer.wrap(copy).getInt(4)&0xffffffffL)==cleanup.token) {
                    // Consume before sending. Never repeat approval, commit or readback.
                    session=cleanup.token;
                    cleanup.token=-1;
                    trace("Matched unfinished panel exit, cancel once");
                    send(EXIT);
                    return;
                }
                if (copy.length!=1 || (copy[0]&255)!=0xb0+mode) {
                    stop("Playback setting unconfirmed. Check the bundled custom firmware.");
                } else {
                    if (cleanup!=null) cleanup.token=-1;
                    release();
                    screen.show(Step.DONE,"Playback setting confirmed.",0);
                }
                return;
            }
            if (dg ? !dgStatus(copy) : copy.length!=16 || !status(copy)) { stop(INVALID); return; }
            if (dg && phase==COPY_FAILED) {
                // A finished attempt has no outstanding GATT operation. Wait for Retry or Exit.
                main.removeCallbacks(timeout);
                return;
            }
            if (automatic && phase==PLAY && detected) return;
            if (opened && !closing && pending==0) {
                main.removeCallbacks(poll);
                main.postDelayed(poll,retrying || (phase!=COPY_FAILED && preview && !accepted) ? 0 : 220);
            }
        });
    }

    private void sendMode() {
        if (log!=null) trace("TX D8 action="+mode+" expected="+(mode==9 ? "B9" : "B8"));
        watch(mode);
        if (!write(control,new byte[]{(byte)0xd8,(byte)mode,0,0,0,0,0,0})) operationFailed();
    }

    private void startProbe() {
        ++probe;
        retrying=detected=false;
        send(BEGIN);
    }

    // Ignore the four subversion bits only. Keep the original code for display.
    private static int chipFamily(byte[] data) {
        switch (ByteBuffer.wrap(data).getInt(11)&0xfffff87f) {
            case 0xe2006802: return 3;
            case 0xe2006803: return 4;
            default: return 2;
        }
    }

    // The optional preview ends before the serial. Never log tag contents.
    private void report(int kind,int state,byte[] data) {
        profile=kind;
        scanState=state;
        pc=-1;
        modelCode=epcHex=epcText="";
        if (data!=null && data.length>=15) {
            ByteBuffer b=ByteBuffer.wrap(data);
            pc=b.getShort(9)&65535;
            if ((data[11]&255)==0xe2)
                modelCode=String.format(java.util.Locale.ROOT,"%08X",b.getInt(11));
            if (data.length==19) {
                int count=Math.min(4,(pc>>11)*2);
                boolean printable=true;
                for (int i=0;i<count;i++) {
                    int v=data[15+i]&255;
                    epcHex+=(i==0 ? "" : " ")+String.format(java.util.Locale.ROOT,"%02X",v);
                    if (v<32 || v>126) printable=false;
                }
                if (printable) epcText=new String(data,15,count,java.nio.charset.StandardCharsets.US_ASCII);
            }
        }
    }

    private boolean dgStatus(byte[] data) {
        if (!opened) return false;
        // An older DG build echoes an unknown action. Only the first probe
        // can fall back. A review or write never changes protocols.
        if (phase==PLAY && !dual && !legacy && data.length==1 && (data[0]&255)==0xd8) {
            trace("RX D8 echo, trying legacy probe");
            legacy=true;
            startProbe();
            return true;
        }
        boolean extended=data.length==15 || data.length==19;
        if ((data.length!=9 && !extended) || (data[0]&255)!=0xd8 ||
                (ByteBuffer.wrap(data).getInt(4)&0xffffffffL)!=session) {
            if (log!=null) trace("RX unmatched length="+data.length+" phase="+phase
                    +(data.length==1 ? String.format(java.util.Locale.ROOT," reply=%02X",data[0]&255) : ""));
            if (data.length!=1 && data.length!=8 && data.length!=9 && !extended) return false;
            if (phase==PLAY) report(0,0,null);
            // A stale token never authorizes an operation.
            if (phase==PLAY && initialProbesLeft>0) {
                if (--initialProbesLeft==0) {
                    opened=false;
                    stop("The board didn’t respond. Clear all slots and reconnect. Older DG01 builds need the bundled update in Swaps → Firmware → Reflash custom.");
                    return true;
                }
                if (!automatic) { startProbe(); return true; }
            }
            if (!automatic) return false;
            if (phase==PLAY) return scanResult(false,"Board busy. Waiting for the next center scan.",0);
            boolean beforeWrite=phase==REVIEW;
            phase=COPY_FAILED;
            screen.show(Step.RETRY,beforeWrite
                    ? "The board lost the reviewed scan before writing. No write was sent. Leave one tag in the center and scan again."
                    : "Board session interrupted during writing or verification. The identifier may be partially written. Scan again to check it.",previous);
            return true;
        }
        initialProbesLeft=0;
        int state=data[1]&255;
        lastContact=SystemClock.elapsedRealtime();
        if (state==1) {
            if (log!=null) trace("RX busy phase="+phase);
            // Start on the first matching probe reply. Refresh probes keep the current cue.
            if (automatic && phase==PLAY && cue==0) light(SLOT_BLUE);
            return phase==PLAY || phase==WRITING || phase==VERIFY;
        }
        int kind=data[8]&255;
        if (log!=null)
            trace("RX board status="+state+" family="+kind+" phase="+phase+" length="+data.length);
        if (kind>4 || (legacy && kind==1) || (kind>=2)!=extended) return false;
        // Only a stopped write may replace the already reviewed PC/model with FIFO bytes.
        boolean raw=state==17 && (data[3]==23 || data[3]==24);
        if (raw) {
            if (!rawRequested || data.length!=19 || (data[17]!=5 && data[17]!=6)) return false;
        } else if (kind>=3 && chipFamily(data)!=kind) return false;
        if (!legacy) dual=true;
        // A stopped write carries diagnostics in place of the print and EPC prefix.
        if (state==17 && (phase!=WRITING || checkOnly || kind<3 || data.length!=19)) return false;
        if (phase==PLAY) report(kind,state,data);
        else if (kind!=profile) return false;
        String type=tagType(kind);
        if (phase==REVIEW && accepted && (state==2 || state==3)) {
            phase=COPY_FAILED;
            screen.show(Step.RETRY,"The board did not accept on-screen confirmation. No write was sent. Use Swaps → Firmware → Reflash custom to update the board.",previous);
            return true;
        }
        if (state==2) {
            if (phase!=PLAY && phase!=REVIEW) return false;
            if (kind!=1 && kind!=3 && kind!=4) return false;
            previous=ByteBuffer.wrap(data).getShort(2)&65535;
            if (automatic && phase==PLAY) return scanResult(true,
                    "Leave only this tag in the middle. Remove all other cards before review.",previous);
            if (checkOnly) {
                close();
                screen.show(Step.INFO,type+"\n"+compatibility(),previous);
            } else if (phase!=REVIEW) {
                review();
            }
            return true;
        }
        if (state==4) {
            if (checkOnly || !accepted || phase!=REVIEW) return false;
            phase=WRITING;
            screen.show(Step.WRITE,"Keep the tag still until verification finishes.",previous);
            if (!closing) send(COMMIT);
            return true;
        }
        if (state==15) {
            if (checkOnly || phase!=WRITING || kind<3) return false;
            phase=VERIFY;
            screen.show(Step.VERIFY,"Reading the identifier again. Keep the tag still.",previous);
            if (!closing) send(COMMIT); // In READBACK the board can only check, never write again.
            return true;
        }
        if (state==5) {
            if (checkOnly || !accepted || (kind==1 ? phase!=WRITING : phase!=VERIFY)) return false;
            trace("Board verified the requested data");
            close();
            screen.show(Step.DONE,kind==1
                    ? "Block 1 verified. You can remove the tag."
                    : "Identifier verified. Remove the tag and try it in the game to check playback.",previous);
            return true;
        }
        String reason;
        switch (state) {
            case 6: reason="Use slot 3 for the tag you want to write. Remove all other cards and stacks."; break;
            case 7: reason="Incomplete NFC-V reply. Use one tag with a readable four-byte block 1 and lock status."; break;
            case 10:
                stop("Reader settings could not be restored. Power the board off and on before continuing. Any write is unverified.");
                return true;
            case 12:
                if (kind!=1) return false;
                reason="Block 1 is locked or protected. No write was sent.";
                break;
            case 8: reason="The tag or its contents changed. No write was sent."; break;
            case 9: reason="Write unverified. This board did not report the cause. The tag may be partly written. Scan again to check it."; break;
            case 17:
                if (log!=null) logFailure(data,raw);
                reason=writeFailure(data,raw);
                if (reason==null) return false;
                break;
            case 13: reason=extended && chipFamily(data)>=3
                    ? "This board firmware does not recognize this chip revision. Use Swaps → Firmware → Reflash custom. No write was sent."
                    : "The chip model is outside the supported ILT and ILT-M writer profiles. No write was sent."; break;
            case 14: reason="Incomplete read or multiple tags. Clear the board, then place just one card in the middle (slot 3)."; break;
            case 16: reason=phase==PLAY ? "The board detected the tag but could not read its chip model. Keep the card centered to retry."
                    : "The board could not confirm the chip again. No write was sent."; break;
            default: return false;
        }
        if (phase==VERIFY) reason="Write unverified. The board could not confirm the saved identifier on the same tag. Scan again before reuse.";
        // The board can reject a commit before sending anything to the tag.
        if (log!=null && (phase!=PLAY || state!=6)) trace("Result "+reason.replace('\n',' '));
        if (kind!=0 && !automatic) reason=type+"\n"+reason;
        if (checkOnly) stop(reason);
        else if (automatic && phase==PLAY) return scanResult(false,reason,
                (state==12 || (extended && (state==13 || state==16))) ? ByteBuffer.wrap(data).getShort(2)&65535 : 0);
        else { phase=COPY_FAILED; screen.show(Step.RETRY,reason,previous); }
        return true;
    }

    private void logFailure(byte[] data, boolean raw) {
        int step=(data[3]&255)-(raw ? 16 : 0);
        String entry="board status=17 family="+(data[8]&255)+" epcWord="+(data[2]&255)+" step="+step;
        if (step>=5 && step<=8) {
            // Byte 16 is the decoded tag code only on step 8. Otherwise it is the reader error.
            entry+=String.format(java.util.Locale.ROOT," irq=%02X %s=%02X length=%d rxBitCtrl=%02X",
                    data[15]&255,step==8 ? "tagCode" : "readerError",data[16]&255,data[17]&255,data[18]&255);
        }
        String fifo=step==7 || step==8 ? "unavailable" : "incomplete";
        if (raw) {
            fifo="";
            for (int i=0;i<data[17];i++) fifo+=String.format(java.util.Locale.ROOT,"%02X",data[9+i]&255);
        }
        trace(entry+" fifo="+fifo);
    }

    private static String writeFailure(byte[] data, boolean raw) {
        int word=data[2]&255, step=(data[3]&255)-(raw ? 16 : 0);
        if (word<1 || word>6) return null;
        String why;
        switch (step) {
            case 0: why="The reader timed out before confirming transmission."; break;
            case 1: why="The board could not prepare the reader. This word was not sent."; break;
            case 2: why="The board could not confirm that the reader started."; break;
            case 3: why="The board lost contact with the reader while checking its reply."; break;
            case 4: why="The reader transmitted but timed out waiting for the tag."; break;
            case 5: why=(data[16]!=0 ? "The reader reported a radio error." : "The reader received an incomplete or unexpected reply."); break;
            case 6: why="The board could not read the complete reply from the reader."; break;
            case 7: why="The reply header or tag handle did not match."; break;
            case 8:
                // GS1 HF Annex I. Only a complete error frame with the matching handle reaches here.
                if ((data[15]&30)!=28 || data[17]!=6 || (data[18]&0x77)!=1) return null;
                // Decode the 1-bit header and 8-bit code independently before claiming a lock.
                int code=((data[9]&127)<<1) | ((data[10]&255)>>7);
                if (raw && (data[9]>=0 || code!=(data[16]&255))) {
                    why="The raw reply disagrees with the board’s tag error. Protection status is unknown.";
                    break;
                }
                switch (data[16]&255) {
                    case 3: why="The tag rejected the memory address or identifier length."; break;
                    case 4: why="The tag reported that this memory is locked."; break;
                    case 11: why="The tag reported insufficient power to write."; break;
                    default: why="The tag rejected the write without a specific reason."; break;
                }
                why+=" Tag code "+(data[16]&255)+".";
                break;
            default: return null;
        }
        if (step>=5 && step<=7)
            why+=String.format(java.util.Locale.ROOT,"\nReader IRQ %02X · error %02X · %d bytes · last bits %d",
                    data[15]&255,data[16]&255,data[17]&255,data[18]&7);
        return "Stopped at word "+(7-word)+" of 6 (EPC "+word+"). "+why+
                (word==6 && step==1 ? " No write was sent." : "\nA partial write is possible. Scan again to check the card.");
    }

    String tagType(int kind) {
        switch (kind) {
            case 1: return "ISO 15693 (NFC-V)";
            case 2: return "Mode 3 · Unknown model";
            case 3: return "Mode 3 · NXP ICODE ILT";
            case 4: return "Mode 3 · NXP ICODE ILT-M";
            default: return "";
        }
    }

    private String compatibility() {
        if (profile==1) return "Experimental NFC-V support. Playback requires Extended Compatibility.";
        return profile==3 ? "Identifier write only. ILT lacks the extra memory for card details."
                : "The board can try to replace the identifier. Playback and stacking are unverified.";
    }

    private boolean scanResult(boolean available,String message,int old) {
        main.removeCallbacks(timeout);
        detected=true;
        if (reviewing && available) { review(); return true; }
        reviewing=false;
        screen.show(available ? Step.READY : Step.INFO,message,old);
        // Publish the scan immediately. A pending light acknowledgement resumes the refresh.
        // Renew blue on each empty scan even if the board missed its optional light tick.
        // A dim phase keeps the center visible without scheduling a competing GATT timer.
        int blue=cue==SLOT_BLUE ? SLOT_DIM_BLUE : SLOT_BLUE;
        if (!closing && (scanState==0 || !light(available ? SLOT_MINT : scanState==6 ? blue : SLOT_AMBER)))
            main.postDelayed(refresh,1000);
        return true;
    }

    void review() {
        if (closing || phase!=PLAY || !opened) return;
        if (pending!=0 || (automatic && !detected)) {
            trace("Review waiting for scan or light callback");
            reviewing=true;
            return;
        }
        if (scanState!=2 || (profile!=1 && profile!=3 && profile!=4)) return;
        main.removeCallbacks(refresh);
        reviewing=false;
        phase=REVIEW;
        String warning=profile==1
                ? "Replace all four bytes of block 1? This can destroy existing data or make the tag unusable."
                : "Replace the current identifier, including any unrelated data in those 12 bytes? A partial write can make this tag unusable.";
        screen.show(Step.CONFIRM,(automatic ? "" : tagType(profile)+"\n"+compatibility()+"\n")+warning+
                " Confirm overwrite starts writing immediately. Keep the tag still.",previous);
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

    // DG sends a single approval only after the explicit overwrite prompt.
    void confirmOverwrite() {
        if (closing || phase!=REVIEW || blank || preview) return;
        trace("Confirm overwrite");
        preview=true;
        screen.show(Step.CHECK,"Confirming the reviewed tag. Keep it still.",previous);
        pump();
    }

    // End the old attempt first. Never reuse the preview, button press,
    // prior tag or session number, even when the selected print is unchanged.
    void retry() {
        if (closing || retrying || !opened || phase!=COPY_FAILED) return;
        trace("Scan again");
        retrying=true;
        screen.show(Step.SCAN,"Waiting for a fresh scan. Leave one card in the center.",0);
        pump();
    }

    private void pump() {
        if (closing || !opened || pending!=0) return;
        main.removeCallbacks(poll);
        long now=SystemClock.elapsedRealtime();
        try {
            if (dg && retrying) send(EXIT);
            else if ((phase!=COPY_FAILED && now-started>=45000) || (phase!=REVIEW && now-lastContact>=2800)) stop("Board session expired. Check the card before reuse.");
            else if (retrying) send(EXIT);
            else if (phase!=COPY_FAILED && preview && !accepted) send(PREVIEW);
            else if (!dg && now-lastContact>=800) send(CONTACT);
            else read();
        } catch (RuntimeException e) { operationFailed(); }
    }

    private void stop(String reason) {
        if (closing) return;
        if (log!=null) trace("ERROR board phase="+phase+" "+reason.replace('\n',' '));
        close();
        screen.show(Step.ERROR,reason,0);
    }

    private void operationFailed() {
        // ATT may reject an operation while the game's ACL is still live.
        // Try one EXIT for an acknowledged session. Never retry a failed EXIT.
        int op=pending;
        if (log!=null) trace("ERROR operation failed pending="+op+" phase="+phase);
        pending=0;
        if (!opened || op==EXIT) { failLink(); return; }
        if (closing) cancelWhenFree();
        else stop(LOST);
    }

    private void failLink() {
        if (!closing && log!=null) trace("ERROR board link lost phase="+phase+" stale="+stale);
        boolean notify=!closing;
        release();
        if (notify) screen.show(Step.ERROR,stale ? BoardCheck.CHANGED+" Check the card before reuse." : LOST,0);
    }

    // Cancel only our acknowledged session. Let a pending operation return
    // first. A dropped callback may leave DG cleanup for the mode check.
    void close() {
        if (closing) return;
        if (log!=null) trace("Close requested phase="+phase+" pending="+pending);
        closing=true;
        main.removeCallbacks(timeout);
        main.removeCallbacks(poll);
        main.removeCallbacks(refresh);
        if (closed || (!opened && pending!=BEGIN)) { release(); return; }
        main.postDelayed(this::release,1000);
        cancelWhenFree();
    }

    private void cancelWhenFree() {
        if (pending!=0 || closed) return;
        try {
            if (opened && control!=null) {
                if (!light(0)) send(EXIT);
            }
            else release();
        } catch (RuntimeException e) { release(); }
    }

    private void release() {
        if (closed) return;
        if (log!=null) trace("Released phase="+phase+" pending="+pending);
        closed=closing=true;
        if (mode==0 && cleanup!=null) {
            if (stale) cleanup.token=-1;
            cleanup.released=true;
            if (cleanup.token>=0) trace("Panel exit unconfirmed, check on playback");
        }
        main.removeCallbacksAndMessages(null);
        BluetoothGatt g=link;
        link=null;
        if (g!=null) try { g.close(); } catch (RuntimeException ignored) { }
    }
}
