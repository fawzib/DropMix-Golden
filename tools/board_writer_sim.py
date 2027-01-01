"""Run the Android writer against the C board over a local fake ATT transport.
No host Bluetooth access. The Java callbacks and firmware handlers are real.
"""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def check_frames(command, folder, firmware, vectors, records, java, javac):
    """Exercise the smaller C3410 path through a complete ISO 15693 frame interface."""
    def build(name, *extra):
        exe = folder / ("frame_" + name + (".exe" if sys.platform == "win32" else ""))
        subprocess.run([*command, "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-DGOLDEN_SLRC610_ONLY", "-DGOLDEN_TEST_COMMAND", *firmware,
                        *extra, ROOT / ("tools/test_" + name + ".c"), "-o", exe], check=True)
        return exe

    mapped = build("type5")
    for args in [[], ["native-faults"], ["target-faults"], ["staged"], *[[str(n)] for n in range(1, 18)]]:
        subprocess.run([mapped, vectors, *args], check=True, timeout=60)
    raw = build("slrc610")
    for mode in "N V M NP VP MP VR MR VS V2 V3 V4 M2 M3 M4 M5 M6 M7".split():
        subprocess.run([raw, vectors, mode], check=True, timeout=60)
    reports = folder / "frame_game.bin"
    game = build("game_report")
    subprocess.run([game, vectors, reports], check=True, timeout=60)
    if not reports.stat().st_size or reports.read_bytes() != records.read_bytes():
        raise AssertionError("Different game reports between frame and register drivers")
    port = ["-UGOLDEN_TEST_COMMAND", "-DGOLDEN_TEST_PACKED", ROOT / "firmware/csr_reader.c"]
    packed = build("type5", *port)
    for option in [[], ["timeout"], ["busy"]]:
        subprocess.run([packed, vectors, *option], check=True, timeout=90, cwd=folder)
    switch = [*port, "-DGOLDEN_TEST_MODE"]
    mapped_switch = [*switch, "-DGOLDEN_MAPPED_ONLY=1", "-DGOLDEN_TEST_MAILBOX"]
    for flags in (switch, mapped_switch):
        switched = build("type5", *flags, "-DGOLDEN_TEST_TRACE")
        options = [[], ["timeout"], ["busy"], ["restore"], ["staged"], ["target-faults"]]
        if flags == mapped_switch:
            options.extend([["profile"], *[[str(n)] for n in range(1, 18)]])
            options.extend([[f"caps-{bits}"] for bits in range(128)])
        for option in options:
            subprocess.run([switched, vectors, *option], check=True, timeout=90, cwd=folder)
    cycle = (folder / "reader-cycle.bin").read_bytes()
    if not cycle or cycle != (folder / "mapped-cycle.bin").read_bytes():
        raise AssertionError("Different register traffic between mapped and full builds")
    print("Identical first Type 5 write and discovery cycle in both builds.", flush=True)
    drivers = {"peripheral": port, "switch": switch, "mapped": mapped_switch}
    for mode in ("frame", "register", *drivers):
        if mode == "register":
            game = build("game_report", "-UGOLDEN_TEST_COMMAND")
        if mode in drivers:
            game = build("game_report", *drivers[mode])
            subprocess.run([game, vectors, reports], check=True, timeout=60)
            if records.read_bytes() != reports.read_bytes():
                raise AssertionError(f"Different game reports through {mode} driver")
        if mode in ("switch", "mapped"):
            faults = [*range(1, 16), *range(0x28, 0x3a), 0x48, *range(0x4a, 0x60)]
            for point in faults:
                subprocess.run([game, vectors, "mode", str(point)], check=True, timeout=15)
            print(f"Reader switch passed {len(faults)} fault cases and writer restore failure.", flush=True)
        if mode == "mapped":
            size = int(subprocess.check_output([game, vectors, "mailbox", "0"], timeout=15))
            if not 100 < size < 4096:
                raise AssertionError("Unexpected transfer count")
            # Each failed transfer permanently isolates the model for one boot.
            for point in range(1, size+5):
                subprocess.run([game, vectors, "mailbox", str(point)], check=True, timeout=10)
            print(f"Mailbox isolated all {size} missing completions and 4 invalid states.", flush=True)
        for point in range(1, 17):
            subprocess.run([game, vectors, "update", str(point)], check=True, timeout=15)
        print(f"Type 5 discovery stopped for update at each of 16 {mode} transfers.", flush=True)
    decoder = folder / ("decode.exe" if sys.platform == "win32" else "decode")
    subprocess.run([*command, "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-I", ROOT, "-DGOLDEN_SLRC610_ONLY", *firmware, ROOT / "firmware/playback.c",
                    ROOT / "tools/xap_record_test.c",
                    "-o", decoder], check=True)
    subprocess.run([decoder, vectors, reports, folder / "decoded.bin"], check=True, timeout=30)
    check_writer(build("writer_link", "-I", ROOT / "tools/csr_mock", ROOT / "firmware/csr_writer.c",
                       ROOT / "firmware/csr_boot.c", ROOT / "firmware/csr_runtime.c"), java, javac)
    print("Frame path passed Android writer, game equivalence, cancellation, deadlines and 35 update handoffs.",
          flush=True)

STUBS = {
    "content.Context": """
public class Context {
    public static final String BLUETOOTH_SERVICE="bluetooth";
    public Object getSystemService(String name) { return new android.bluetooth.BluetoothManager(); }
    public Context getApplicationContext() { return this; }
}""",
    "app.Activity": "public class Activity extends android.content.Context {}",
    "os.Build": "public class Build { public static class VERSION { public static int SDK_INT=33; } }",
    "os.Looper": "public class Looper { public static Looper getMainLooper() { return null; } }",
    "os.SystemClock": """
public class SystemClock {
    static long now;
    public static long elapsedRealtime() { return now; }
    public static void elapse(long ms) {
        if (ms<0) throw new AssertionError("Clock cannot go backward");
        now+=ms;
    }
}""",
    "os.Handler": """
import java.util.*;
import java.util.function.IntConsumer;
public class Handler {
    public static IntConsumer advance;
    static class Item {
        Handler owner;
        long at,seq;
        Runnable r;
    }
    static long seq;
    static PriorityQueue<Item> queue = new PriorityQueue<>(
        Comparator.<Item>comparingLong(i->i.at).thenComparingLong(i->i.seq));
    public Handler(Looper l) {}
    public void post(Runnable r) { postDelayed(r,0); }
    public void postDelayed(Runnable r,long ms) {
        Item i=new Item(); i.at=SystemClock.now+ms; i.seq=seq++; i.r=r; i.owner=this;
        queue.add(i);
    }
    public void removeCallbacks(Runnable r) { queue.removeIf(i->i.owner==this && i.r==r); }
    public void removeCallbacksAndMessages(Object tag) { queue.removeIf(i->i.owner==this); }
    public static void next() {
        Item i=queue.remove();
        if (i.at>SystemClock.now && advance!=null) advance.accept((int)(i.at-SystemClock.now));
        SystemClock.now=Math.max(SystemClock.now,i.at);
        i.r.run();
    }
    public static boolean empty() { return queue.isEmpty(); }
}""",
    "bluetooth.BluetoothProfile": """
public interface BluetoothProfile { int STATE_CONNECTED=2,GATT=7; }""",
    "bluetooth.BluetoothManager": """
import java.util.*;
public class BluetoothManager {
    public static String[] names={"DropMix"};
    public List<BluetoothDevice> getConnectedDevices(int profile) {
        List<BluetoothDevice> result=new ArrayList<>();
        for (String name:names) result.add(new BluetoothDevice(name));
        return result;
    }
}""",
    "bluetooth.BluetoothDevice": """
import android.content.Context;
public class BluetoothDevice {
    String name;
    BluetoothDevice(String name) { this.name=name; }
    public String getName() { return name; }
    public BluetoothGatt connectGatt(Context c,boolean auto,BluetoothGattCallback cb) {
        assert !auto;
        BluetoothGatt g=new BluetoothGatt(cb);
        cb.onConnectionStateChange(g,0,2);
        return g;
    }
}""",
    "bluetooth.BluetoothGattCallback": """
public class BluetoothGattCallback {
    public void onConnectionStateChange(BluetoothGatt g,int status,int state) {}
    public void onServicesDiscovered(BluetoothGatt g,int status) {}
    public void onServiceChanged(BluetoothGatt g) {}
    public void onCharacteristicRead(BluetoothGatt g,BluetoothGattCharacteristic c,int status) {}
    public void onCharacteristicRead(BluetoothGatt g,BluetoothGattCharacteristic c,byte[] data,int status) {}
    public void onCharacteristicWrite(BluetoothGatt g,BluetoothGattCharacteristic c,int status) {}
}""",
    "bluetooth.BluetoothGattService": """
import java.util.UUID;
public class BluetoothGattService {
    final UUID uuid;
    BluetoothGattService(UUID u) { uuid=u; }
    public UUID getUuid() { return uuid; }
    public BluetoothGattCharacteristic getCharacteristic(UUID id) {
        if (uuid.toString().startsWith("00001016-")) {
            String field=id.toString().substring(0,8);
            if (!java.util.Arrays.asList("00001011","00001013","00001014","00001018").contains(field)
                    || field.equals(BluetoothGatt.omit)
                    || !id.toString().endsWith("-d102-11e1-9b23-00025b00a5a5")) return null;
            return new BluetoothGattCharacteristic(this,id);
        }
        if (id.toString().equals("7a820320-c88e-4776-a290-8d29cc367711"))
            return new BluetoothGattCharacteristic(this,id);
        if (!BluetoothGatt.hasWriter || !id.toString().equals("01a2c08d-2e29-7da6-ad8f-a55ebc367212")) return null;
        return new BluetoothGattCharacteristic(this,id);
    }
}""",
    "bluetooth.BluetoothGattCharacteristic": """
import java.util.UUID;
public class BluetoothGattCharacteristic {
    public static final int PROPERTY_READ=2,PROPERTY_WRITE=8,WRITE_TYPE_DEFAULT=2;
    private final BluetoothGattService service;
    final UUID id;
    byte[] bytes;
    BluetoothGattCharacteristic(BluetoothGattService s,UUID id) { service=s; this.id=id; }
    public BluetoothGattService getService() { return service; }
    public UUID getUuid() { return id; }
    public int getProperties() { return BluetoothGatt.props; }
    public byte[] getValue() { return bytes; }
    public void setWriteType(int t) { assert t==WRITE_TYPE_DEFAULT; }
    public boolean setValue(byte[] b) { bytes=b; return true; }
}""",
    "bluetooth.BluetoothGatt": """
import java.util.*;
import java.util.function.Function;
import android.os.Build;
public class BluetoothGatt {
    public static final int GATT_SUCCESS=0,GATT_WRITE_NOT_PERMITTED=3;
    public static boolean hasWriter=true,game=true,service=true,skipRead,failNextRead,failExit;
    public static boolean loader=false,updater=true;
    public static String omit="";
    public static int props=10,reads,writes,mutation=-1;
    public static Function<String,String> transport;
    public static BluetoothGatt last;
    public final BluetoothGattCallback cb;
    public boolean closed;
    BluetoothGatt(BluetoothGattCallback c) { cb=c; last=this; }
    public boolean discoverServices() { cb.onServicesDiscovered(this,0); return true; }
    public BluetoothGattService getService(UUID id) {
        if (loader && id.toString().equals("00001010-d102-11e1-9b23-00025b00a5a5")) return new BluetoothGattService(id);
        if (updater && id.toString().equals("00001016-d102-11e1-9b23-00025b00a5a5")) return new BluetoothGattService(id);
        if (game && id.toString().equals("0001cfd4-2730-4bb8-b160-502596e4c2fe")) return new BluetoothGattService(id);
        if (service && id.toString().equals("dfa1e1dc-9d5e-4d97-8461-8d0c00c53410")) return new BluetoothGattService(id);
        return null;
    }
    public boolean readCharacteristic(BluetoothGattCharacteristic c) {
        assert !closed;
        assert c.getService().getUuid().toString().equals("dfa1e1dc-9d5e-4d97-8461-8d0c00c53410");
        reads++;
        if (failNextRead) { failNextRead=false; return false; }
        if (skipRead) return true;
        String s=transport.apply("R");
        byte[] data=new byte[s.length()/2];
        for (int i=0;i<data.length;i++) data[i]=(byte)Integer.parseInt(s.substring(i*2,i*2+2),16);
        if (mutation>=0 && data.length==16) data[mutation]^=1;
        if (Build.VERSION.SDK_INT>=33) cb.onCharacteristicRead(this,c,data,s.equals("-")?1:0);
        else { c.bytes=data; cb.onCharacteristicRead(this,c,s.equals("-")?1:0); }
        Arrays.fill(data,(byte)0); // The callback must have copied its input.
        return true;
    }
    int dispatch(BluetoothGattCharacteristic c,byte[] b,int mode) {
        assert !closed && mode==2 && b.length==9 && b[0]==1;
        assert c.getUuid().toString().equals("01a2c08d-2e29-7da6-ad8f-a55ebc367212");
        assert c.getService().getUuid().toString().equals("dfa1e1dc-9d5e-4d97-8461-8d0c00c53410");
        writes++;
        if (b[1]==4 && failExit) return 1;
        String s="W";
        for (byte v:b) s+=String.format(Locale.ROOT,"%02x",v&255);
        String result=transport.apply(s);
        cb.onCharacteristicWrite(this,c,"ok".equals(result)?0:"denied".equals(result)?GATT_WRITE_NOT_PERMITTED:1);
        return 0;
    }
    public boolean writeCharacteristic(BluetoothGattCharacteristic c) {
        assert Build.VERSION.SDK_INT<33;
        return dispatch(c,c.bytes,2)==0;
    }
    public int writeCharacteristic(BluetoothGattCharacteristic c,byte[] b,int mode) {
        assert Build.VERSION.SDK_INT>=33;
        return dispatch(c,b,mode);
    }
    public void close() { assert !closed; closed=true; }
}""",
}

HARNESS = """
package com.hasbro.dropmix.preservation;
import java.io.*;
import java.util.*;
import java.util.function.*;
import android.app.Activity;
import android.os.*;
import android.bluetooth.*;
import static com.hasbro.dropmix.preservation.BoardWriter.Step.*;

public class TestLink implements BoardWriter.Screen {
    BufferedReader input;
    PrintWriter output;
    BoardWriter writer;
    BoardWriter.Step phase;
    String note;
    int old;
    boolean cancelAtCheck;
    String exchange(String s) {
        try {
            output.println(s);
            String result=input.readLine();
            if (result==null) throw new AssertionError("Board stopped at "+s);
            return result;
        } catch (IOException e) { throw new AssertionError(e); }
    }
    public void show(BoardWriter.Step step,String message,int previous) {
        phase=step; note=message; old=previous;
        if (step==CHECK && cancelAtCheck) writer.close();
    }
    void start(int id) {
        assert Handler.empty();
        writer=new BoardWriter(id,this);
        writer.start(new Activity());
    }
    void until(BooleanSupplier done) {
        for (int i=0;!done.getAsBoolean() && i<1000;i++) {
            if (Handler.empty()) break;
            Handler.next();
        }
        assert done.getAsBoolean() : phase+" "+note;
    }
    void await(BoardWriter.Step target) { until(()->phase==target); }
    void idle() { until(Handler::empty); }
    void tick(int ms,boolean down) { assert "ok".equals(exchange("T"+ms+" "+(down?1:0))); }
    int[] query() {
        return Arrays.stream(exchange("Q").split(" ")).mapToInt(Integer::parseInt).toArray();
    }
    void released(int id,int writes) {
        tick(1300,false);
        int[] q=query();
        assert q[0]==id && q[1]==writes && q[2]==0 && q[3]==0 && q[6]==16 : Arrays.toString(q);
        assert BluetoothGatt.last.closed && Handler.empty();
    }
    void arm() { until(()->phase==WAIT && note.contains("Press and release")); tick(20,false); }
    void press() { tick(100,true); tick(20,false); }
    void noService() {
        start(21211); await(ERROR); idle();
        assert BluetoothGatt.reads==0 && BluetoothGatt.writes==0;
    }
    void run(String catalog) {
        BluetoothManager.names=new String[]{"DropMix OTA"}; noService();
        BluetoothManager.names=new String[]{"DropMix","DropMix second"}; noService();
        BluetoothManager.names=new String[]{"DropMix"};
        BluetoothGatt.loader=true; noService();
        new BoardCheck(this).start(new Activity()); await(ERROR); idle();
        assert BluetoothGatt.reads==0 && BluetoothGatt.writes==0;
        BluetoothGatt.loader=false; BluetoothGatt.updater=false; noService();
        BluetoothGatt.updater=true;
        for (String field:new String[]{"00001011","00001013","00001014","00001018"}) {
            BluetoothGatt.omit=field; noService();
        }
        BluetoothGatt.omit="";
        BluetoothGatt.service=false; noService();
        assert note.contains("PR03");
        BluetoothGatt.service=true; BluetoothGatt.game=false; noService();
        BluetoothGatt.game=true; BluetoothGatt.hasWriter=false; noService();
        BluetoothGatt.hasWriter=true; BluetoothGatt.props=2; noService();
        BluetoothGatt.props=10;
        BluetoothGatt.skipRead=true;
        new BoardCheck(this).start(new Activity()); until(()->BluetoothGatt.reads>0);
        BluetoothGatt.last.cb.onServiceChanged(BluetoothGatt.last);
        await(ERROR); idle();
        assert note.contains("changed") && BluetoothGatt.last.closed && BluetoothGatt.writes==0;
        BluetoothGatt.skipRead=false;
        BluetoothGatt.mutation=0;
        start(21211); await(ERROR); idle(); assert BluetoothGatt.writes==0;
        BluetoothGatt.mutation=-1;
        assert "ok".equals(exchange("C0"));
        start(21211); until(()->phase==WAIT && note.contains("Place one"));
        assert query()[1]==0;
        // Several heartbeats must keep PLACE alive beyond three seconds.
        long end=SystemClock.elapsedRealtime()+4000;
        until(()->SystemClock.elapsedRealtime()>=end);
        assert query()[3]==1;
        assert "ok".equals(exchange("C1"));
        arm();
        assert query()[1]==0 && note.contains("Steady blue");
        press(); await(DONE); idle();
        int first=query()[1]; assert first==13;
        released(21211,first);

        Build.VERSION.SDK_INT=30;
        start(45134); await(CONFIRM);
        assert old==21211;
        press(); tick(300,false);
        assert query()[1]==first && query()[3]==2;
        writer.confirmOverwrite(); arm();
        assert query()[1]==first && note.contains("Pulsing amber");
        press(); await(DONE); idle();
        int second=query()[1]; assert second>first;
        released(45134,second);

        // Lose the target at release. Even after it returns, a failed
        // or interrupted Retry must never send another BEGIN or PREVIEW.
        for (int sdk:new int[]{30,33}) for (int fault=0;fault<4;fault++) {
            Build.VERSION.SDK_INT=sdk;
            start(21211); await(CONFIRM); writer.confirmOverwrite(); arm();
            assert "ok".equals(exchange("C0"));
            press(); await(RETRY);
            assert note.contains("before writing") && query()[3]==7;
            assert "ok".equals(exchange("C1"));
            int sent=BluetoothGatt.writes, read=BluetoothGatt.reads;
            BluetoothGatt.failExit=fault==0;
            writer.retry(); writer.retry();
            BluetoothGatt.failExit=false;
            if (fault==0) {
                await(ERROR); idle(); tick(3100,false);
            } else {
                Handler.next(); // EXIT acknowledged, waiting for a fresh game scan.
                assert query()[3]==6;
                if (fault==1) writer.close();
                if (fault==2) BluetoothGatt.last.cb.onConnectionStateChange(BluetoothGatt.last,0,0);
                if (fault==3) BluetoothGatt.mutation=5; // Next status belongs to a different session.
                if (fault!=1) await(ERROR);
                idle();
                BluetoothGatt.mutation=-1;
            }
            assert BluetoothGatt.writes==sent+1 && BluetoothGatt.reads==read+(fault==3 ? 1 : 0);
            released(45134,second);
        }
        System.out.println("Eight interrupted retries cleared without another BEGIN, PREVIEW or tag write.");

        // Revoke the cached service while armed. No EXIT can use the old handle.
        Build.VERSION.SDK_INT=33;
        start(21211); await(CONFIRM); writer.confirmOverwrite(); arm();
        int operations=BluetoothGatt.reads+BluetoothGatt.writes;
        BluetoothGatt.last.cb.onServiceChanged(BluetoothGatt.last);
        await(ERROR); idle();
        assert note.contains("changed") && BluetoothGatt.last.closed;
        assert BluetoothGatt.reads+BluetoothGatt.writes==operations;
        tick(3100,false); released(45134,second);
        Build.VERSION.SDK_INT=30;

        start(21211); await(CONFIRM); writer.close(); idle(); released(45134,second);
        start(21211); await(CONFIRM); writer.confirmOverwrite(); arm();
        BluetoothGatt.failNextRead=true;
        await(ERROR); idle();
        assert query()[3]==6; // EXIT canceled immediately, before the 3s heartbeat timeout.
        released(45134,second);
        start(21211); await(CONFIRM); writer.confirmOverwrite(); arm();
        assert "ok".equals(exchange("G")); // Game service lost during the button press.
        await(ERROR); idle(); released(45134,second);
        start(21211); await(CONFIRM); writer.confirmOverwrite(); arm();
        assert "ok".equals(exchange("O")); // Updater lost during the button press.
        await(ERROR); idle(); released(45134,second);
        start(21211); await(CONFIRM); writer.confirmOverwrite(); arm();
        assert "ok".equals(exchange("H")); // Same numeric handle, different game owner generation.
        await(ERROR); idle(); released(45134,second);
        start(21211); await(CONFIRM); writer.confirmOverwrite(); arm();
        assert "ok".equals(exchange("D"));
        BluetoothGatt.last.cb.onConnectionStateChange(BluetoothGatt.last,0,0);
        await(ERROR); idle(); press(); tick(1300,false);
        assert "ok".equals(exchange("B")); released(45134,second);
        start(21211); await(CONFIRM);
        int attempts=BluetoothGatt.writes;
        BluetoothGatt.failExit=true; writer.close(); idle();
        assert BluetoothGatt.writes==attempts+1;
        BluetoothGatt.failExit=false;
        tick(3100,false); released(45134,second);
        start(21211); await(CONFIRM); writer.confirmOverwrite(); arm();
        tick(2040,true); tick(20,false); await(ERROR); idle(); released(45134,second);

        // Closing while a BEGIN is awaiting its callback must still send EXIT.
        int count=BluetoothGatt.writes;
        start(21211); until(()->BluetoothGatt.writes>count);
        writer.close(); idle(); assert BluetoothGatt.writes==count+2;
        released(45134,second);

        start(21211); await(CONFIRM);
        BluetoothGatt.mutation=11;
        await(ERROR); idle(); released(45134,second);
        BluetoothGatt.mutation=-1;
        // The phone can vanish during a pending read. Firmware cancels locally.
        start(21211); await(CONFIRM);
        BluetoothGatt.skipRead=true; await(ERROR); idle();
        released(45134,second);
        BluetoothGatt.skipRead=false;
        int prior=45134, total=0;
        for (String entry:catalog.split(",")) {
            int id=Integer.parseInt(entry);
            Build.VERSION.SDK_INT=(total%2==0 ? 33 : 30);
            start(id); await(CONFIRM);
            assert old==prior && query()[1]==second;
            writer.confirmOverwrite(); arm();
            assert query()[1]==second;
            press(); await(DONE); idle();
            int writes=query()[1];
            assert writes>second;
            released(id,writes);
            second=writes;
            prior=id;
            total++;
        }
        assert total==440;
        System.out.println("All 440 printed IDs passed Android selection, CSR access, overwrite, physical press and simulated center-slot playback lookup.");
        start(21211); await(CONFIRM);
        assert "ok".equals(exchange("U"));
        await(ERROR); idle();
        assert query()[1]==second && query()[2]==0 && query()[6]==0;
        System.out.println("Android and C writer passed including loader refusal, updater fields, changed services, stock refusal, heartbeat, preview, physical press, overwrite, hold, cancel, owner change, disconnect, failed ATT, stale response, timeout and update.");
    }
    public static void main(String[] args) throws Exception {
        Process board=new ProcessBuilder(args[0]).redirectError(ProcessBuilder.Redirect.INHERIT).start();
        TestLink h=new TestLink();
        h.input=new BufferedReader(new InputStreamReader(board.getInputStream(),"US-ASCII"));
        h.output=new PrintWriter(new OutputStreamWriter(board.getOutputStream(),"US-ASCII"),true);
        BluetoothGatt.transport=h::exchange;
        Handler.advance=ms->h.tick(ms,false);
        try { h.run(args[1]); }
        finally { h.output.close(); }
        assert board.waitFor()==0;
    }
}
"""


def compile_client(folder, javac, *extra):
    """Use the production writer and the same Android stubs with either board peer."""
    sources = [ROOT / "launcher" / name for name in ("BoardWriter.java", "BoardCheck.java", "BoardReport.java", "AppLog.java")]
    for key, text in STUBS.items():
        package, _, cls = key.rpartition(".")
        name = folder / (cls + ".java")
        name.write_text("package android." + package + ";\n" + text, encoding="utf-8")
        sources.append(name)
    harness = folder / "TestLink.java"
    harness.write_text(HARNESS, encoding="utf-8")
    sources.append(harness)
    sources.extend(extra)
    subprocess.run([javac, "--release", "8", "-encoding", "UTF-8", "-d", folder, *sources],
                   check=True, timeout=60)


def check_writer(exe, java, javac):
    for case in range(1, 10):
        subprocess.run([exe, str(case)], stdin=subprocess.DEVNULL, check=True, timeout=5)
    print("CSR startup simulation passed for 9 diagnostic, update and runtime fault cases.")
    for case in "FRUSWPNQTLDCBHKZ":
        subprocess.run([exe, case], stdin=subprocess.DEVNULL, check=True, timeout=10)
    print("CSR clock and timers passed rollover, allocation failure, stale expiry and update checks.")
    db = (ROOT / "firmware/golden_service.db").read_text(encoding="utf-8")
    board = (ROOT / "firmware/board.h").read_text(encoding="utf-8")
    client = "".join((ROOT / "launcher" / name).read_text(encoding="utf-8")
                     for name in ("BoardCheck.java", "BoardWriter.java"))
    ids = [re.search(rf'{name} = UUID.fromString\("([a-f0-9-]+)"\)', client)[1]
           for name in ("SERVICE", "REPORT", "CONTROL")]
    assert re.findall(r"uuid\s*:\s*0x([A-F0-9]+)", db) == [s.replace("-", "").upper() for s in ids]
    assert ids[0] in board and ids[2] in board
    assert re.findall(r"properties\s*:\s*\[([^]]+)\]", db.replace(" ", "")) == ["read", "read,write"]
    assert db.replace(" ", "").count("flags:[FLAG_IRQ,FLAG_DYNLEN]") == 2
    table = (ROOT / "firmware/catalog.inc").read_text(encoding="utf-8").split("*/", 1)[1]
    printed = re.findall(r"\b\d+\b", table)
    assert len(printed) == len(set(printed)) == 440
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        compile_client(folder, javac)
        subprocess.run([java, "-ea", "-cp", folder, "com.hasbro.dropmix.preservation.TestLink", exe, ",".join(printed)],
                       check=True, timeout=60)


if __name__ == "__main__":
    check_writer(*sys.argv[1:])
