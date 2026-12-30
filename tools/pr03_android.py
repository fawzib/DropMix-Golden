"""Run Golden's Android BoardWriter against the compiled XAP application.
The Java Android API, GATT transport, selected inputs and radio are simulated.
All reader, tag, stack and storage state is private. No devices or firmware output.
"""
import argparse
from copy import deepcopy
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

import pr03_start
from board_writer_sim import compile_client
from pr03_play import require
from pr03_radio import CAPABILITY, OFF, RegisterModel, bind_radio
from pr03_reboot import Machine, RestartSelection, clone
from pr03_routes import Lease, Writer
from pr03_start import EXCLUSIVE
from pr03_update import ACCESS, READ
from pr03_writer import INVENTORY, sticker
from xap_objects import measure

CLIENT = """
package com.hasbro.dropmix.preservation;
import android.bluetooth.BluetoothGatt;
import android.os.Build;
import android.os.Handler;
import android.os.SystemClock;
import java.io.*;
import static com.hasbro.dropmix.preservation.BoardWriter.Step.*;

public class TestXap extends TestLink {
    void mark(String name) { assert "ok".equals(exchange(name)); }
    void finish(String name) {
        idle();
        assert Handler.empty() && BluetoothGatt.last.closed;
        tick(1300,false);
        mark(name);
    }
    void scan(String first, String next, String label, String extra) {
        int writes=BluetoothGatt.writes, reads=BluetoothGatt.reads;
        BluetoothGatt.transport=key->{
            assert "R".equals(key);
            return BluetoothGatt.reads-reads==1 ? first : next;
        };
        new BoardCheck(this).start(new android.app.Activity());
        await(INFO);
        idle();
        assert note.contains(label) && note.contains(extra) : note;
        assert BluetoothGatt.reads==reads+2 && BluetoothGatt.writes==writes;
        assert BluetoothGatt.last.closed && Handler.empty();
    }
    void trial() {
        Build.VERSION.SDK_INT=33;
        start(22);
        until(()->phase==WAIT && note.contains("Place one"));
        long end=SystemClock.elapsedRealtime()+3700;
        until(()->SystemClock.elapsedRealtime()>=end);
        mark("place");
        arm();
        press();
        await(DONE);
        finish("blank");
        Build.VERSION.SDK_INT=30;
        start(189);
        await(CONFIRM);
        assert old==22;
        writer.close();
        finish("cancel");
        start(189);
        await(CONFIRM);
        assert old==22;
        writer.confirmOverwrite();
        arm();
        press();
        await(DONE);
        finish("overwrite");
        Build.VERSION.SDK_INT=33;
        for (String path:new String[]{"hold","silent"}) {
            start(210);
            await(CONFIRM);
            assert old==189;
            writer.confirmOverwrite();
            arm();
            if ("hold".equals(path)) {
                tick(2000,true);
                tick(40,true);
                tick(20,false);
                await(ERROR);
                assert note.contains("canceled"): note;
            } else {
                // Only the writer client goes away. No EXIT can reach the
                // board. Its own clock and the game link are still running.
                BluetoothGatt.last.cb.onConnectionStateChange(BluetoothGatt.last,0,0);
                await(ERROR);
                assert note.contains("communication failed"): note;
                int sent=BluetoothGatt.writes;
                tick(1600,false);
                tick(1510,false);
                assert sent==BluetoothGatt.writes;
            }
            finish(path);
        }
        start(210);
        await(CONFIRM);
        assert old==189;
        writer.confirmOverwrite();
        arm();
        press();
        mark("swap");
        await(RETRY);
        assert note.contains("Copy unverified") && !BluetoothGatt.last.closed : note;
        writer.close();
        finish("refused");
    }
    String timed(String request) {
        String[] pair=exchange(SystemClock.elapsedRealtime()+" "+request).split(" ",2);
        long delay=Long.parseLong(pair[0]);
        assert delay>=0 && delay<2200;
        SystemClock.elapse(delay);
        return pair[1];
    }
    void timedTrial() {
        BluetoothGatt.transport=this::timed;
        Build.VERSION.SDK_INT=33;
        start(22);
        await(ERROR);
        idle();
        assert note.contains("only the target in the center") && BluetoothGatt.last.closed;
        assert Handler.empty() && BluetoothGatt.writes==1;
        for (String path:new String[]{"blank","overwrite","protected","retry","hold"}) {
            boolean blank="blank".equals(path), replace="overwrite".equals(path);
            Build.VERSION.SDK_INT=replace ? 30 : 33;
            // After a protected card, Retry owns the next session.
            if (!"retry".equals(path)) start(blank || "hold".equals(path) ? 22 : replace ? 189 : 210);
            if (!blank) {
                await(CONFIRM);
                assert old==(replace ? 22 : "hold".equals(path) ? 210 : 189);
                writer.confirmOverwrite();
            }
            until(()->phase==WAIT && note.contains("Press and release"));
            assert note.contains(blank ? "Steady blue" : "Pulsing amber");
            assert "ok".equals(timed("button "+path));
            if (blank || replace || "retry".equals(path)) await(DONE);
            else if ("protected".equals(path)) {
                await(RETRY);
                assert note.contains("failed before writing") : note;
                long untilMs=SystemClock.elapsedRealtime()+46000;
                until(()->SystemClock.elapsedRealtime()>=untilMs);
                assert phase==RETRY && !BluetoothGatt.last.closed : note;
                writer.retry();
                writer.retry(); // A double tap still sends only one Exit.
                continue;
            } else {
                await(ERROR);
                assert note.contains("canceled") : note;
            }
            idle();
            assert Handler.empty() && BluetoothGatt.last.closed;
            SystemClock.elapse(1300);
            assert "ok".equals(timed("check "+path));
        }
    }
    public static void main(String[] args) throws Exception {
        TestXap c=new TestXap();
        c.input=new BufferedReader(new InputStreamReader(System.in,"US-ASCII"));
        c.output=new PrintWriter(new OutputStreamWriter(System.out,"US-ASCII"),true);
        if (args.length==1 && "survey".equals(args[0])) {
            c.timedTrial();
            return;
        }
        BluetoothGatt.transport=c::exchange;
        Handler.advance=ms->c.tick(ms,false);
        c.trial();
        if (args.length>0) {
            assert args.length==4;
            Handler.advance=null;
            Build.VERSION.SDK_INT=30;
            c.scan(args[0],args[1],"Slot 2   ·   2 native cards","Slot 1   ·   No card recognized");
            Build.VERSION.SDK_INT=33;
            c.scan(args[2],args[3],"Slot 3   ·   Golden sticker · NFC-V","Slot 1   ·   No scan");
            c.mark("reports");
        }
    }
}
"""


def run_client(folder,jdk,transaction,packets):
    harness = folder/"TestXap.java"
    harness.write_text(CLIENT,encoding="utf-8")
    compile_client(folder,jdk/"javac",harness)
    proc = subprocess.Popen([jdk/"java","-ea","-cp",folder,
                             "com.hasbro.dropmix.preservation.TestXap",*packets],
                            stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="ascii")
    try:
        for index,line in enumerate(proc.stdout):
            require(index<1000,"Android test exceeded request budget")
            reply = transaction(line.strip())
            print(reply,file=proc.stdin,flush=True)
        require(proc.wait(timeout=20)==0,"Android client test failed")
    finally:
        proc.stdin.close()
        proc.stdout.close()
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=20)


def timed_survey(stock,normal,folder,jdk,receivers=(),reference=None):
    """Run the production Android writer on the same timeline as the XAP timer.

    A request arriving mid-callback waits for the active radio window to close.
    The application samples the physical switch when the board timer expires.
    The host supplies the pin, responses and service times, never a write command
    on behalf of Java. All hardware and wireless scheduling remain simulated.
    """
    from pr03_survey import NxpAir, Survey, TimedNxp, empty_scan, game_reports, linked, update
    source=linked(normal,permission=None)
    # The receiving game never binds a writer or sends a Golden command.
    player=linked(normal,permission=False)
    w=Survey(stock,source)
    if reference is not None:
        from pr03_store import Storage, exercise as check_location
        from pr03_start import Shutdown

        class LinkedStorage(Shutdown,Storage):
            pass

        locator = LinkedStorage(stock,source)

    restore_states={}
    def check_update():
        update(stock,source,w)
        if reference is not None:
            check_location(locator,reference,w.mem)
            if checks[-1] in ("overwrite","protected"):
                # Restore on copies so the Java retry still uses its live session.
                restore_states[checks[-1]]=w.mem.copy()
    w.aux=source.aux
    w.load(source,2)
    w.wanted,w.grants,w.approve=2,0,True
    # Include the tag's simulated programming delay on every write.
    d=w.device=TimedNxp(40,"SLIX2")
    d.air_overhead=1000
    d.program_us=20000
    w.storage=d.cc+[3,0,0xfe]+[0]*45
    w.present=True
    d.us=origin=9000
    due=pressed=released=None
    starts=[]
    checks=[]
    waits=[]
    contacts=[]
    reports=[]
    protected=False
    refused=False
    begin=0

    def transaction(line):
        nonlocal due,pressed,released,protected,begin,refused
        elapsed,request=line.split(" ",1)
        wanted=origin+1000*int(elapsed)
        require(wanted>=d.us,"Android clock regressed")
        while due is not None and due<=wanted:
            require(due>=d.us,"overlapping board timer")
            d.us=due
            w.now=due//1000
            down=pressed is not None and pressed<=due<released
            if protected and due>=released:
                d.status=2
            phase=w.phase()
            count=d.starts
            current=w.tick(down,0)
            if phase in (2,3,7) and phase==current:
                require(count==d.starts,"idle input tick scanned the field")
            due=d.us+20000 if current else None
        d.us=max(wanted,d.us)
        w.now=d.us//1000
        wait=(d.us-wanted+999)//1000
        waits.append(wait)
        result="ok"
        if request=="R":
            w.log.clear()
            w.event(ACCESS,61,READ)
            require(len(w.log)==1 and w.log[0][:2]==("reply",0) and len(w.log[0][2])==16,
                    "missing timed status")
            result=bytes(w.log[0][2]).hex()
        elif request.startswith("W"):
            command=bytes.fromhex(request[1:])
            if not refused:
                require(command[1]==1,"expected first placement request")
                w.command(list(command))
                require(w.log==[("reply",0xa03,())] and not w.actions and not w.writes and
                        w.phase()==0,"missing native scan started a writer")
                refused=True
                return str(wait)+" denied"
            if command[1]==4:
                require(protected and w.phase()==7 and not w.writes and d.status==2 and
                        w.storage==d.cc+sticker(189)[4:] and not d.lines and d.antenna==OFF and
                        d.us-begin>45000000 and contacts.count(3)>40,
                        "retry did not preserve the failed session")
                checks.append("protected")
                check_update()
                print("Timed Android waited for Retry without writing for over 45 seconds.")
                protected=False
                pressed=released=None
                d.status=0
            if command[1]==1:
                require(w.phase()==0 and due is None,"retry before release")
                # Start with an empty game scan. Leave the sticker in place
                # between sessions. Only the game supplies observations.
                game=deepcopy(source)
                game.mem=w.mem
                if not starts:
                    empty_scan(game,w.now)
                else:
                    prior=(22,189,189,210)[len(starts)-1]
                    # Schedule a normal game sweep just before the request.
                    # The model advances its clock while empty slots listen.
                    game.scan_ms=w.now-100
                    radio=game.device=NxpAir("SLIX2",game=True)
                    radio.us=game.scan_ms*1000
                    require(radio.identity==d.identity,"game changed the sticker")
                    game.scan_sticker(w.storage,2,prior,full=True,uid=radio.identity,mode=0x80)
                    require(radio.us<=d.us and radio.releases==[1]*5 and
                            w.mem[w.symbol["native_target"]]==3 and not radio.isolations and
                            not radio.checks_seen,"previous sticker lost during game-to-writer handoff")
                    print("Game still reports print",prior,"before session",len(starts)+1,flush=True)
            w.command(list(command))
            require(w.log==[("reply",0,())],"timed command rejected")
            if command[1]==1:
                require(due is None and w.phase()==1 and command[8]==2,"bad timer opening")
                starts.append((int.from_bytes(command[2:6],"big"),int.from_bytes(command[6:8],"big")))
                begin=d.us
                due=begin+20000
            elif command[1]==4:
                require(w.phase()==6,"retry did not exit the failed session")
            elif command[1]==2:
                contacts.append(len(starts))
            else:
                require(command[1]==3 and w.phase()==3,"unexpected timed control")
        elif request.startswith("button "):
            require(w.phase()==3 and not w.writes and pressed is None,"premature write or button")
            pressed=d.us+41000
            released=pressed+(2100000 if request=="button hold" else 100000)
            protected=request=="button protected"
        else:
            require(request.startswith("check ") and w.phase()==0 and due is None and
                    not d.lines and d.antenna==OFF and w.actions[-1]==("exclusive",0),
                    "timed session retained writer or antenna")
            path=request.split()[1]
            checks.append(path)
            expected={"blank":[1,*range(2,13),1],"overwrite":[1,11,12,1],"retry":[1,11,12,1],"hold":[]}
            status={"blank":4,"overwrite":4,"retry":4,"hold":1}
            card=22 if path=="blank" else 189 if path=="overwrite" else 210
            require(w.writes==expected[path] and w.storage==d.cc+sticker(card)[4:] and
                    w.mem[w.symbol["state"]+1]==status[path] and bool(d.status)==protected,
                    "bad timed result "+path)
            if w.writes:
                # The writer stays centered. Reuse the finished sticker
                # in a separate game at each physical position.
                for slot in range(5):
                    reports.append(game_reports(stock,player,w.storage,slot,card))
            check_update()
            print("Timed Android",path,len(w.writes),"writes, card",card,
                  "elapsed through check",(d.us-begin)//1000,"ms",flush=True)
            w.writes.clear()
            pressed=released=None
            protected=False
            d.status=0
        return str(wait)+" "+result

    run_client(folder,jdk,transaction,["survey"])
    require(checks==["blank","overwrite","protected","retry","hold"] and
            starts==[(1,22),(2,189),(3,210),(4,210),(5,22)] and 1 in contacts and 5 in contacts and
            0<max(waits)<2200,"incomplete Android survey")
    print("Timed Android survey passed",len(contacts),"heartbeats, max queue delay",
          max(waits),"ms and ten update outcomes.")
    if receivers:
        from test_game_app import survey_reports
        for apk in receivers:
            survey_reports(apk,reports)
        if reference is not None:
            from pr03_store import settings_peer
            from pr03_xuv import android_restore
            require(list(restore_states)==["overwrite","protected"],"missing restore states")
            for path,ram in restore_states.items():
                require(ram[source.symbol["writer"]]==int(path=="protected"),
                        "wrong writer state at Settings handoff")
                for apk in receivers:
                    print(apk.name,"Settings after",path,flush=True)
                    android_restore(apk,settings_peer(stock,source,ram,reference))


def check(stock,elf,run,symbols,folder,jdk):
    source = Machine(stock,elf,run,symbols)
    source.setup_lamps(stock)
    source.start(0,False,False)
    exercise(stock,source,folder,jdk)


def exercise(stock,source,folder,jdk):
    symbols = source.symbol
    source.mem[source.platform+2] = INVENTORY
    if not source.vector_sites:
        source.mem[source.platform+6] = EXCLUSIVE
    bind_radio(source)
    source.advertise()
    source.open_att()
    source.open_link()
    source.pair()
    require(source.live_owner(),"no current game connection")
    packets = []
    if source.vector_sites:
        from pr03_packing import check_reports
        samples = check_reports(stock,source)
        packets = [samples[i].hex() for i in (0,1,6,7)]
    w = Writer(stock,source)
    w.aux = source.aux
    w.load(source,2)
    w.device = Lease()
    w.storage = CAPABILITY+[3,0,0xfe]+[0]*45
    commands, reads, stages = [], [], []
    clock = 0
    next_tick = None

    checked = False

    def transaction(line):
        nonlocal checked, clock, next_tick
        if line=="reports":
            require(packets and not checked and len(stages)==6, "unexpected Android report check")
            checked = True
            print("Android BoardCheck displayed a stack and a mapped sticker with zero writes.")
            return "ok"
        if line=="R":
            w.log.clear()
            w.event(ACCESS,61,READ)
            require(len(w.log)==1 and w.log[0][:2]==("reply",0) and len(w.log[0][2])==16,
                    "missing compiled GATT response")
            data = bytes(w.log[0][2])
            reads.append(data[6])
            return data.hex()
        if line.startswith("W"):
            data = list(bytes.fromhex(line[1:]))
            w.command(data)
            require(w.log==[("reply",0,())],"writer command refused")
            if data[1]==1:
                require(next_tick is None and w.phase()==1 and data[8]==2,"wrong opening")
                next_tick = clock+20
            commands.append(tuple(data))
            return "ok"
        if line.startswith("T"):
            duration,down = map(int,line[1:].split())
            require(0<duration<=2000 and down in (0,1),"invalid time step")
            until = clock+duration
            while next_tick is not None and next_tick<=until:
                w.now = 9+next_tick
                current = w.tick(bool(down),0)
                next_tick = next_tick+20 if current else None
            clock = until
            w.now = 9+clock
            return "ok"
        if line=="place":
            require(not w.device.frames and w.phase()==1 and not w.writes and
                    sum(c[1]==2 for c in commands)>=4,"missing Android heartbeats")
            w.present = True
        elif line=="swap":
            require(w.phase()==4 and not w.writes,"late target change")
            w.device.mismatch = (w.device.probes+2,1,2)
        else:
            require(line in ("blank","cancel","overwrite","hold","silent","refused") and
                    not w.phase() and next_tick is None and not w.device.lines and
                    w.device.antenna==OFF and w.actions[-1]==("exclusive",0),
                    "missing writer release "+line)
            card = 22 if line in ("blank","cancel") else 189
            require(w.storage==CAPABILITY+sticker(card)[4:],"incorrect tag "+line)
            if line in ("cancel","hold","silent","refused"):
                result = 3 if line=="refused" else 1
                require(not w.writes and w.mem[symbols["state"]+1]==result,
                        "unexpected tag write or result")
            else:
                require(w.writes[0]==w.writes[-1]==1 and len(w.writes)>=3,"missing publication")
                game = deepcopy(source)
                game.device = RegisterModel(game=True)
                game.scan_sticker(w.storage,2,card)
            if line=="refused":
                require(w.device.stopped and w.device.frozen==(w.storage,[]),"wrong failed write")
            print(line,"writes",len(w.writes),"card",card,"session",len(stages)+1,flush=True)
            w.writes.clear()
            stages.append(line)
        return "ok"

    run_client(folder,jdk,transaction,packets)
    require(checked==bool(packets), "missing Android report check")
    require(stages==["blank","cancel","overwrite","hold","silent","refused"],"incomplete Android session")
    starts = [c for c in commands if c[1]==1]
    require([int.from_bytes(bytes(c[2:6]),"big") for c in starts]==[1,2,3,4,5,6] and
            [256*c[6]+c[7] for c in starts]==[22,189,189,210,210,210] and
            [c[6:] for c in commands if c[1]==3]==[(0,0,1),(0,22,2)]+[(0,189,2)]*3 and
            sum(c[1]==4 for c in commands)==2,"Android command order")
    print(len(reads),"Android status reads and",len(commands),"commands through compiled GATT access.")
    updater = RestartSelection(stock,source)
    for storage in (0,1):
        for accepted in (False,True):
            updater.attempt(clone(w),storage,accepted)
    print("Four simulated stock update outcomes after Android writer exit. No loader or board.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler",type=Path)
    for key in ("binutils","reference","stock-apk","jdk-bin"):
        parser.add_argument("--"+key,type=Path,required=True)
    profiles=parser.add_mutually_exclusive_group()
    profiles.add_argument("--also-packed", action="store_true",
                        help="Run the same Java client against the unpacked controller via its resident events")
    profiles.add_argument("--also-survey",action="store_true",
                          help="Run the timed Java client against the expanded five-antenna controller")
    parser.add_argument("--playback-apk",type=Path,action="append",default=[],
                        help="Test a local ARM64 app on actual post-write reports, repeat for each APK")
    parser.add_argument("--sdk-v6-header",help="Check storage discovery against the SDK v6 bootloader.img or - for its header")
    args = parser.parse_args()
    reference = None
    if args.sdk_v6_header:
        if not args.also_survey:
            parser.error("--sdk-v6-header requires --also-survey")
        from pr03_store import read_reference
        reference = read_reference(args.sdk_v6_header)
    if args.playback_apk and not args.also_survey:
        parser.error("--playback-apk requires --also-survey")
    with tempfile.TemporaryDirectory() as directory:
        def linked(stock,elf,run,symbols,fixtures=None):
            check(stock,elf,run,symbols,Path(directory),args.jdk_bin.resolve(strict=True))
        def packed(stock,source,gate,fixtures):
            require(source.process==gate.symbol["golden_event"], "expected resident event handler")
            source.expected_registration = (316,source.services)
            print("Testing the Java writer after XAP expansion through the resident handler.")
            exercise(stock,source,Path(directory),args.jdk_bin.resolve(strict=True))
        import pr03_packing
        import pr03_survey
        original_survey=pr03_survey.check_survey
        def survey(stock,source,gate,quiet_reader):
            if reference is not None and args.playback_apk:
                from pr03_store import settings_peer
                from pr03_xuv import android_restore
                for apk in args.playback_apk:
                    print(apk.name,"Settings on held restart after reader stall",flush=True)
                    peer=settings_peer(stock,quiet_reader,quiet_reader.mem,reference,gate)
                    android_restore(apk,peer)
            # Exercise Java on an independent copy of the actual expansion.
            # Keep all survey and interrupted-restart controls in the same run.
            timed_survey(stock,source,Path(directory),args.jdk_bin.resolve(strict=True),args.playback_apk,reference)
            return original_survey(stock,source,gate,quiet_reader)
        from check_firmware import XAP
        packing=args.also_packed or args.also_survey
        flags = [*XAP, "-ftree-pre", "-fno-tree-sink"] if packing else XAP[:]
        # Share the flag list already imported by the other measurement modules.
        XAP[:] = flags
        with (patch.object(pr03_start,"check_start",linked),
              patch.object(pr03_packing,"check_normal",packed),
              patch.object(pr03_survey,"check_survey",survey)):
            measure(Path(directory),args.compiler.resolve(strict=True),args.binutils,None,
                    args.reference,args.stock_apk,mapped_only=True,check_packing=packing,
                    check_survey=args.also_survey)
