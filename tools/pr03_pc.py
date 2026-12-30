"""Direct PC check for the one verified C3410 PR03 stock rebuild.

No file picker or alternate target. Pin the stock file, parser and board.
A device transaction must use one continuous connection to its own loader.
"""
import asyncio
from datetime import datetime
from hashlib import sha256
import os
from pathlib import Path
import struct
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"firmware/probe"))
import check_pr03
from test_update_transfer import Transfer, setup, TRANSFER_REFS, METADATA, START, CONFIG

LOCAL = Path(os.environ["LOCALAPPDATA"])/"DropMix-Golden"/"stock-rebuild"
FILE = LOCAL/"PR03"/"C3410_CSR_PR03_update.img"
APK = ROOT/"input"/"DropMix_1.9.0_dbg-sig.apk"
SHA = "05e99d0952c2746ab6ee5a98972f66d8ed50bc680048dc4bee53d8893e936b78"
WIRE = "710eed051e7cef219bea16a089b33a377326d6018e57ba8a7a84c2b9ba0cdb45"
VERSION = b"C3410_CSR_GTR_PR03"
CHUNKS = 1909


class Stop(Exception):
    """Only fixed diagnostic text is safe to display and log."""


def expect(ok, reason):
    if not ok:
        raise Stop(reason)


def verify():
    raw = FILE.read_bytes()
    expect(len(raw) == 305427 and sha256(raw).hexdigest() == SHA, "Stock file check failed.")
    words = [int(line[10:14],16) for line in raw.splitlines()[1:]]
    data = struct.pack("<19088H", *words)
    expect(sha256(data).hexdigest() == WIRE, "Stock payload check failed.")
    return raw, data


def ota(n):
    return f"0000{n:04x}-d102-11e1-9b23-00025b00a5a5"


def game(n):
    return f"{n:04x}cfd4-2730-4bb8-b160-502596e4c2fe"


def info(n):
    return f"0000{n:04x}-0000-1000-8000-00805f9b34fb"


APP, LOADER = ota(0x1016), ota(0x1010)
REV, SELECT, DATA, CONTROL, CONFIGURE = map(ota,(0x1011,0x1013,0x1014,0x1015,0x1017))
FIELDS = {REV, SELECT, DATA, CONTROL, CONFIGURE, ota(0x1019)}


class StockImage:
    """Use the pinned original image parser and merge routines locally.

    Never call a radio from the Android emulator. Keep private per-board
    settings in the current session only, with no persistence or raw logs.
    """
    def __init__(self):
        raw, self.payload = verify()
        stock = []
        app, profile, create = setup(APK, Transfer, TRANSFER_REFS, stock_text=stock)
        expect(raw == stock[0].encode("ascii"), "The rebuilt file differs from the original.")
        d = self.d = create(False)
        with ZipFile(APK) as apk:
            d.image(app, raw.decode("ascii"), apk.read(METADATA))
        expect(d.snapshot() == self.payload, "File parser changed the input.")
        d.begin(profile[-1])
        d.reopened()
        d.complete()
        expect(d.application == (APP, SELECT) and set(d.fields) == FIELDS and
               (d.loader,d.field,d.data,d.config) == (LOADER,CONTROL,DATA,CONFIGURE),
               "Updater interface mismatch.")
        self.used = False

    def prepare(self, settings):
        """Require the exact configuration widths and the normal stock callbacks."""
        expect(not self.used and len(settings) == len(CONFIG), "Incomplete or repeated settings.")
        self.used = True
        d = self.d
        d.decision(1)
        shadow = bytearray(self.payload)
        for (num, offset, words), block in zip(CONFIG,settings):
            expect(len(block) == 2*words, "Unexpected board settings length.")
            d.ack(d.config, bytes([num]), 0x20624dc)
            d.now += .375
            d.tick()
            pos = START+2*offset
            shadow[pos:pos+len(block)] = block
            d.supply(bytes(block))
        d.run(0x1a79d20, d.UPDATER, limit=50000)
        expect(d.word(24)==13 and d.get(d.IMAGE+48)&1, "The original image merge failed.")
        merged = d.snapshot()
        # Only the two checksum words may change outside the four input blocks.
        shadow[:2] = merged[:2]
        shadow[12:14] = merged[12:14]
        expect(merged == shadow, "Unexpected modification outside the board settings.")
        # Generate the whole transfer before the first programming command.
        d.ack(d.field, b"\x02", 0x2068e24)
        packets = []
        for i in range(CHUNKS):
            chunk = merged[i*20:i*20+20]
            expect(d.word(24)==14 and d.word(0x40)==i and not d.finished and
                   d.io and d.io[:2] == (DATA,chunk), "Packet verification failed.")
            packets.append(d.io[1])
            d.ack(DATA,chunk,0x207aa3c)
        expect(len(packets[-1])==16 and d.word(24)==15 and d.word(0x40)==CHUNKS and
               d.io[:2]==(CONTROL,b"\x04") and d.finished==[(15,d.io)],
               "Invalid final operation.")
        d.ack(CONTROL,b"\x04",0x1a7c2f8)
        expect(d.io is None and b"".join(packets)==merged, "Invalid completion sequence.")
        return packets


def self_test():
    stock = StockImage()
    cfg = [stock.payload[START+2*offset:START+2*(offset+n)] for _,offset,n in CONFIG]
    expect(b"".join(stock.prepare(cfg)) == stock.payload, "Stock rehearsal disagrees with file.")


def field(c, service, uuid, prop):
    group = c.services.get_service(service)
    attr = group.get_characteristic(uuid) if group else None
    expect(attr and (prop in attr.properties or
                     (prop=="notify" and "indicate" in attr.properties)),
           "Missing required Bluetooth field or permission.")
    return attr


async def read(c, service, uuid):
    a = field(c, service, uuid, "read")
    return await asyncio.wait_for(c.read_gatt_char(a, use_cached=False), 7)


async def write(c, service, uuid, data):
    a = field(c, service, uuid, "write")
    await asyncio.wait_for(c.write_gatt_char(a, data, response=True), 9)


async def verify_game(c, show, *, empty):
    expect(not c.services.get_service(LOADER) and c.services.get_service(game(1)),
           "Expected the normal game profile. No update requested.")
    revision = (await read(c,info(0x180a),info(0x2a26))).rstrip(b"\0 ")
    expect(revision==VERSION, "Expected stock C3410 PR03.")
    expect(await read(c,APP,REV)==b"\x06" and await read(c,APP,SELECT)==b"\x01",
           "Unexpected updater or active application.")
    field(c,APP,SELECT,"write")
    batt = await read(c,info(0x180f),info(0x2a19))
    expect(len(batt)==1 and batt[0]<=100, "Battery level unavailable.")
    show(f"Stock PR03 confirmed. Application 1, updater 6, battery {batt[0]}%.")
    q = asyncio.Queue()
    def notify(_, buf):
        if len(buf)>=18 and buf[2]==0xa3:
            q.put_nowait(tuple(buf[3:8]))
    async def request():
        while not q.empty():
            q.get_nowait()
        await write(c,game(1),game(2),bytes([0xa3,0x9f])+bytes(6))
        return await asyncio.wait_for(q.get(), 4)
    response = field(c,game(1),game(3),"notify")
    await c.start_notify(response,notify)
    try:
        for _ in range(3):
            counts = await request()
            expect(all(v<128 for v in counts), "Incomplete slot response.")
            if empty:
                expect(sum(counts)==0, "Clear the five play slots before installing.")
            await asyncio.sleep(.3)
    finally:
        await c.stop_notify(response)
    show("Three fresh slot reports. "+("Board clear." if not sum(counts) else "Card present."))
    return batt[0]


async def paired_board():
    from winrt.windows.devices.bluetooth import BluetoothLEDevice
    from winrt.windows.devices.enumeration import DeviceInformation, DeviceInformationKind
    from winrt.windows.foundation import IPropertyValue
    q = BluetoothLEDevice.get_device_selector_from_pairing_state(True)
    key = "System.Devices.Aep.DeviceAddress"
    endpoints = await DeviceInformation.find_all_async(q,[key],DeviceInformationKind.ASSOCIATION_ENDPOINT)
    matches = [item for item in endpoints if item.pairing.is_paired
               and item.name.strip().lower().startswith("dropmix")]
    expect(len(matches)==1, "Windows needs exactly one paired DropMix board.")
    address = matches[0].properties[key]
    if not isinstance(address,str):
        address = address.as_(IPropertyValue).get_string()
    expect(bool(address), "Windows did not identify the paired board.")
    return address.replace("-",":").upper()


def advertised(target, device, ad):
    if device.address.upper() != target:
        return False
    name = (ad.local_name or "").strip().lower()
    return bool(name in ("dropmix","dropmix ota") or game(1) in ad.service_uuids
                or LOADER in ad.service_uuids or APP in ad.service_uuids)


async def discover(target, seconds):
    from bleak import BleakScanner
    d = await BleakScanner.find_device_by_filter(
        lambda device,ad: advertised(target,device,ad), timeout=seconds)
    expect(d and d.address.upper()==target, "No fresh advertisement from the paired board.")
    return d


def connect(device):
    from bleak import BleakClient
    return BleakClient(device, timeout=18, winrt={"use_cached_services":False})


async def loader_check(c):
    expect(c.services.get_service(LOADER) and not c.services.get_service(game(1))
           and not c.services.get_service(APP), "Could not identify a separate live loader.")
    fields = {ch.uuid for ch in c.services.get_service(LOADER).characteristics}
    expect(FIELDS <= fields, "Incomplete loader discovery.")
    for uuid in (CONFIGURE, DATA, CONTROL):
        field(c, LOADER, uuid, "write")
    field(c,LOADER,DATA,"read")
    expect(await read(c,LOADER,REV)==b"\x06", "Incompatible loader version.")
    status = await read(c,LOADER,CONTROL)
    if status == b"\0":
        raise Stop("Loader reported 0. The PC cannot complete this branch. No programming requested.")
    expect(status == b"\x01", "Loader did not report ready. No programming requested.")


async def install(c, image, show, pause=asyncio.sleep):
    await loader_check(c)
    show("Loader version 6 reported ready. Checking board settings.")
    values = []
    try:
        for num, offset, words in CONFIG:
            await write(c,LOADER,CONFIGURE,bytes([num]))
            await pause(.375)
            block = bytearray(await read(c,LOADER,DATA))
            expect(len(block)==2*words, "Board settings have unexpected length. No programming requested.")
            values.append(block)
        chunks = image.prepare(values)
    finally:
        for block in values:
            block[:] = bytes(len(block))
    try:
        expect(c.is_connected, "Loader disconnected before programming.")
        show("Prepared all 1,909 packets. Starting transfer. Keep power connected.")
        await write(c,LOADER,CONTROL,b"\x02")
        for i, chunk in enumerate(chunks, 1):
            await write(c,LOADER,DATA,chunk)
            if i%100==0 or i==CHUNKS:
                show(f"Board acknowledged {i:,} of {CHUNKS:,} packets.")
        await write(c,LOADER,CONTROL,b"\x04")
    except Exception:
        raise Stop("Transfer unverified. Keep the board powered. No automatic retry or reset.") from None
    finally:
        chunks.clear()
    show("Final control acknowledged. Waiting for a fresh game connection.")


async def operation(action, show, *, wait=60):
    from bleak.backends.winrt.util import allow_sta
    allow_sta()
    verify()
    show("Rebuilt PR03 verified. All 305,427 file bytes match.")
    if action=="test":
        self_test()
        show("Offline test passed. 1,909 packets, 38,176 bytes. No board connection.")
        return
    expect(action in ("check","install"), "Unknown menu command.")
    image = None
    if action=="install":
        self_test()
        image = StockImage()
    target = await paired_board()
    show("Listening for the paired board. Close Golden and tap the top button once.")
    d = await discover(target,wait)
    async with connect(d) as c:
        expect(c.address.upper()==target,"Unexpected device.")
        if c.services.get_service(game(1)):
            await verify_game(c,show,empty=action=="install")
            if action=="install":
                raise Stop("Normal game mode. PC loader entry is unverified. No switch or update requested.")
            show("Game-mode check passed. No firmware operations.")
            return
        if action=="check":
            await loader_check(c)
            show("Loader reports ready. No firmware operations.")
            return
        await install(c,image,show)
        await asyncio.sleep(5.5)
    await asyncio.sleep(2)
    d = await discover(target,60)
    async with connect(d) as c:
        expect(c.address.upper()==target, "Unexpected device on return.")
        await verify_game(c,show,empty=False)
    show("Transfer acknowledged and PR03 game service confirmed. Cold start and card play still need testing.")


def execute(action, output, wait=60):
    log = LOCAL/"PC-test.log"
    def show(message):
        line = datetime.now().strftime("%Y-%m-%d %H:%M:%S")+"  "+message
        try:
            with log.open("a",encoding="utf-8") as handle:
                handle.write(line+"\n")
        except OSError:
            pass
        output(line)
    try:
        asyncio.run(operation(action,show,wait=wait))
        return True
    except Stop as exc:
        show(str(exc))
    except (asyncio.TimeoutError,TimeoutError):
        show("Bluetooth timed out. No update success confirmed.")
    except Exception as exc:
        show(f"Stopped ({type(exc).__name__}). No update success confirmed.")
    return False


def menu():
    import tkinter as tk
    from tkinter import messagebox, ttk
    from queue import Queue
    from threading import Thread
    ui = tk.Tk()
    ui.title("DropMix Golden   /   Board update")
    scaling = max(1.,ui.winfo_fpixels("1i")/96)
    width = min(int(760*scaling),ui.winfo_screenwidth()-50)
    height = min(int(560*scaling),ui.winfo_screenheight()-90)
    ui.geometry(f"{width}x{height}")
    ui.minsize(min(width,700), min(height,500))
    ui.configure(bg="#141927")
    panel = tk.Frame(ui,bg="#141927",padx=24,pady=19)
    panel.pack(fill="both",expand=True)
    def label(text,size=10,fg="#c4cde2",bold=False):
        tk.Label(panel,text=text,bg="#141927",fg=fg,anchor="w",justify="left",wraplength=width-58,
                 font=("Segoe UI",size,"bold" if bold else "normal")).pack(fill="x")
    label("DROPMIX   /   GOLDEN                                      WINDOWS BLUETOOTH",10,"#5de4cd",True)
    label("Stock firmware   PR03",23,"#ffffff",True)
    label("C3410 board     •     Rebuilt stock     •     38,176 bytes     •     1,909 packets")
    label("SHA-256   "+SHA,9)
    label("Use fresh batteries and empty all five slots. Close Golden on your other devices.",10,"#f8cb81")
    label("Installation requires an active, ready loader. This menu never forces a mode change.",10)
    controls = tk.Frame(panel,bg="#141927")
    controls.pack(fill="x",pady=15)
    status = tk.StringVar(value="Ready to check")
    tk.Label(panel,textvariable=status,bg="#141927",fg="#5de4cd",anchor="w",
             font=("Segoe UI",11,"bold")).pack(fill="x")
    bar=ttk.Progressbar(panel,maximum=CHUNKS)
    bar.pack(fill="x",pady=(5,10))
    history = tk.Text(panel,bg="#0b101a",fg="#ecf0fa",relief="flat",padx=12,pady=10,
                      font=("Consolas",10),wrap="word",state="disabled")
    history.pack(fill="both",expand=True)
    events, buttons = Queue(), []
    active = False

    def close():
        if not active:
            ui.destroy()
        else:
            status.set("Wait for the current operation to finish.")
    ui.protocol("WM_DELETE_WINDOW",close)

    def launch(action):
        nonlocal active
        if active:
            return
        if action=="install" and not messagebox.askokcancel(
                "Install rebuilt stock PR03?",
                "This writes the verified PR03 image only to the paired board in ready loader mode. "
                "A power or Bluetooth interruption may prevent startup. Keep the board and computer powered.",
                default="cancel",parent=ui):
            return
        active=True
        for btn in buttons:
            btn.config(state="disabled")
        status.set({"test":"Rehearsing offline","check":"Checking paired board",
                    "install":"Verifying prerequisites"}[action])
        bar["value"]=0
        def run():
            events.put(execute(action,events.put))
        Thread(target=run,daemon=False).start()

    for title,kind in (("Rehearse offline","test"),("Check paired board","check"),("Install PR03 from loader","install")):
        btn=tk.Button(controls,text=title,command=lambda a=kind:launch(a),relief="flat",
                      font=("Segoe UI",10,"bold"),padx=12,pady=7,
                      bg="#5de4cd" if kind=="check" else "#303950",
                      fg="#101823" if kind=="check" else "#ffffff")
        btn.pack(side="left",padx=(0,8))
        buttons.append(btn)
    def update():
        nonlocal active
        while not events.empty():
            msg=events.get_nowait()
            if isinstance(msg,bool):
                active=False
                status.set("Check complete" if msg else "Stopped   /   See the log below")
                for btn in buttons:
                    btn.config(state="normal")
                continue
            if "Board acknowledged " in msg:
                bar["value"]=int(msg.split("acknowledged ")[1].split()[0].replace(",",""))
                status.set("Transferring   /   Keep the board and PC powered")
            history.config(state="normal")
            history.insert("end",msg[11:]+"\n")
            history.see("end")
            history.config(state="disabled")
        ui.after(100,update)
    update()
    ui.mainloop()


if __name__=="__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("test","check","install"))
    args=parser.parse_args()
    if args.action:
        sys.exit(0 if execute(args.action,lambda line:print(line,flush=True),120) else 1)
    menu()
