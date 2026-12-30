"""Offline ARM64 tests of the update decision, Settings selection and prompt.

Uses the two known ARM64 builds and Unicorn. No Bluetooth, OTA implementation, board
access, APK changes or persistent ARM state. The UI is a test double.
"""
from hashlib import sha256
from pathlib import Path
import re
from struct import iter_unpack, pack, unpack_from
import sys
from zipfile import ZipFile

from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm64_const import UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_SP, UC_ARM64_REG_X0, UC_ARM64_REG_X1
from check_pr03 import METADATA, verify

KNOWN = {
    "3fe353cae0b87fa76e640cac8bdc261951b630e5375a544f47fffb951120bc99":
        "b80c8defdc3297cf91dab23dc11970e933d25fcad651eccc0c368fe104b82ec1",
    "6771256e1414cc2eb94ca664abeb8055b9c51b777c4104c504a40a96f8de09bc":
        "3d57bfc744bbee0d2273c78f0e85a7e68be239de895d125ef82b430979c903f7",
}


def settings_event(level, meta, rel):
    # UnityPy located settings_menu_canvas component 14934 and FirmwareUpdate
    # button 16577 in this exact level0. Check the serialized reference in
    # both directions and the enabled string-valued persistent listener.
    menu, control = 3878688, 4423504
    if (unpack_from("<Iq", level, menu+116) != (0, 16577) or
            unpack_from("<Iq", level, control+16) != (1, 1092)):
        raise ValueError("unexpected Settings button")
    event = control+264
    if (unpack_from("<IIqI6s2xI", level, event) != (1, 0, 14934, 6, b"Select", 5) or
            unpack_from("<I14s2xII", level, event+88) != (14, b"firmwareupdate", 0, 2)):
        raise ValueError("unexpected Settings listener")
    # Resolve the actual Select method by name, class and method index in
    # the two pinned IL2CPP builds. The serialized string is the test input.
    name, owner = unpack_from("<II", meta, 1963264 + 56*56387)
    typename, = unpack_from("<I", meta, 8398260 + 104*owner)
    fields, = unpack_from("<I", meta, 8398260 + 104*owner+48)
    field, = unpack_from("<I", meta, 7758908 + 16*(fields+7))
    if (meta[828756+typename:828756+typename+14] != b"Menu_Settings\0" or
            meta[828756+name:828756+name+7] != b"Select\0" or
            meta[828756+field:828756+field+21] != b"firmwareUpdateButton\0"):
        raise ValueError("unexpected menu dispatch")
    index, = unpack_from("<i", meta, 1963264 + 56*56387+24)
    return rel[rel[0x2b8df18]+8*index], level[event+92:event+106].decode()


def display_actions(level, meta, rel):
    # The serialized yes_button and close button listeners both target
    # firmware_update_canvas component 17718. Confirm has no argument.
    # Dismiss receives false. Validate before simulating those controls.
    if unpack_from("<Iq", level, 4649304+16) != (1, 491):
        raise ValueError("unexpected display component")
    actions = {}
    for control, script, label, mode, mid in (
            (4720616, 1093, b"Confirm", 1, 46807), (4034592, 1092, b"Dismiss", 6, 46817)):
        event = control+264
        if (unpack_from("<Iq", level, control+16) != (1, script) or
                unpack_from("<IIqI7sxI", level, event) != (1, 0, 17718, 7, label, mode) or
                unpack_from("<II", level, event+92) != (0, 2)):
            raise ValueError("unexpected display listener")
        method = 1963264+56*mid
        name, owner = unpack_from("<II", meta, method)
        typename, = unpack_from("<I", meta, 8398260+104*owner)
        if (not meta.startswith(b"FirmwareUpdateDisplay\0", 828756+typename) or
                not meta.startswith(label+b"\0", 828756+name)):
            raise ValueError("unexpected display method")
        index, = unpack_from("<i", meta, method+24)
        actions[label] = rel[rel[0x2b8df18]+8*index]
    return actions


def run(apk):
    profile = []
    verify(apk, profile=profile)
    # Use the actual public Firmware Revision String in the Settings
    # application image, both as the comparison target and the stock case.
    stock_revision, = (c.firmware_revision for s in profile for c in s.fields if c.firmware_revision)
    with ZipFile(apk) as archive:
        code = archive.read("lib/arm64-v8a/libil2cpp.so")
        meta = archive.read(METADATA)
        level = b"".join(archive.read("assets/bin/Data/level0.split"+str(i)) for i in range(5))
    if KNOWN.get(sha256(code).hexdigest()) != sha256(meta).hexdigest():
        raise ValueError("expected original 1.9.0 or Golden 1.2.7/1.2.8 ARM64 and matching metadata")
    if sha256(level).hexdigest() != "16453195e45670434fdbf715d345e0b07f4dbb3a1812c0208d6eebaab94dcfab":
        raise ValueError("unrecognized scene")
    # UnityPy identified level0 object 16436 as ClashConfig (script 466).
    # Read its saved public build fields in their serialized order.
    config = level[4173816:4177900]
    if sha256(config).hexdigest() != "8839e8acee59080abd3272865ca53e6ae0ac2519cf28bb81b39e4a7fb9fe0278":
        raise ValueError("unrecognized ClashConfig")
    _, _, _, ship, *_ = unpack_from("<8I", config, 4020)
    # Use the packaged expression referenced by the version parser. See also
    # tools/test_cards.py for the runtime's string literal mapping.
    rel = {p: v for p, k, v in iter_unpack("<QQQ", code[0x9ad8:0x73a4b8]) if k == 0x403}
    select, action = settings_event(level, meta, rel)
    controls = display_actions(level, meta, rel)
    usage = {rel[0x29f5628 + 8*i]: v & 0x1fffffff
             for i, v in iter_unpack("<II", meta[9372020:11099012]) if v >> 29 == 5}
    pattern_slot = rel[0x2c00bc8]
    size, start = unpack_from("<II", meta, 272 + 8*usage[pattern_slot])
    pattern = meta[140648+start:140648+start+size].decode()
    if pattern != r"^C3410_CSR_GTR_PR(\d+)$":
        raise ValueError("unexpected version expression")
    label_slot = rel[0x2bc6db0]
    size, start = unpack_from("<II", meta, 272+8*usage[label_slot])
    button = meta[140648+start:140648+start+size].decode()
    delegates = {rel[0x29f5628 + 8*i]: v & 0x1fffffff
                 for i, v in iter_unpack("<II", meta[9372020:11099012]) if v >> 29 == 3}
    callback_slot = rel[0x2be35f0]
    callback_id = delegates[callback_slot]
    method_index, = unpack_from("<i", meta, 1963264+56*callback_id+24)
    callback_entry = rel[rel[0x2b8df18]+8*method_index]
    if callback_id != 65530 or callback_entry != 0x1a80e3c:
        raise ValueError("unexpected prompt delegate")

    u = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    u.mem_map(0x730000, 0x2a00000)
    u.mem_write(0x730000, code[0x730000:0x2240000])
    u.mem_write(0x23b6628, code[0x23b6628:0x23b6628+7*4])  # Select jump table
    for p in (0x2bab178, 0x2bceab8, 0x2ba6e50):
        u.mem_write(rel[p], pack("<Q", 0x3050000))  # managed type descriptors
    pointers = bytearray(0x2c456a0-0x2b8f4b0)
    for p, v in rel.items():
        if 0x2b8f4b0 <= p < 0x2c456a0:
            pointers[p-0x2b8f4b0:p-0x2b8f4b0+8] = pack("<Q", v)
    u.mem_write(0x2b8f4b0, bytes(pointers))
    obj, latest, current, asset, expr = range(0x3000000, 0x3000500, 0x100)
    match, vtable, groups, done = 0x3010000, 0x3011000, 0x3012000, 0x3020000
    u.mem_write(pattern_slot, pack("<Q", expr))
    u.mem_write(obj+24, pack("<3Q", latest, asset, asset))
    u.mem_write(match, pack("<Q", vtable))
    u.mem_write(vtable+0x150, pack("<Q", groups))
    labels = {latest: stock_revision, asset: stock_revision.rsplit("_", 1)[-1], expr: pattern}
    hits = {}
    # Use local, volatile objects for ClashConfig, popup manager and controls.
    config_obj, popup, ui, text, updater = range(0x3060000, 0x3065000, 0x1000)
    settings, dictionary, selected, unknown = range(0x3070000, 0x3074000, 0x1000)
    display, widget, translated = 0x3080000, 0x3081000, 0x3082000
    labels[translated] = "localized text"
    for ptr, instance in ((0x2b979d0, config_obj), (0x2bf87f8, popup), (0x2c15260, display),
                          (0x2c16080, updater), (0x2c09f48, settings), (0x2c3d820, dictionary)):
        u.mem_write(rel[ptr], pack("<Q", instance+0x400))
        u.mem_write(instance+0x4a0, pack("<Q", instance+0x600))
        u.mem_write(instance+0x600, pack("<Q", instance))
    u.mem_write(dictionary+0x600, pack("<Q", 0))  # Build the menu dictionary on first Select.
    u.mem_write(updater+0x600, pack("<Q", 0))    # Awake installs this singleton.
    for offset in (0x18, 0x38, 0x40, 0x48, 0x50, 0x58, 0x60, 0x68):
        u.mem_write(display+offset, pack("<Q", widget))
    u.mem_write(rel[0x2c189a0], pack("<Q", 0x3050000))
    labels[selected] = action
    labels[unknown] = action + "_unknown"
    for ref in (0x2c32108, 0x2ba1c60, 0x2bce9c8, 0x2b9e530, 0x2bed260, 0x2bd20a8, 0x2c36bf8):
        slot = rel[ref]
        n, pos = unpack_from("<II", meta, 272+8*usage[slot])
        labels[slot] = meta[140648+pos:140648+pos+n].decode()
        u.mem_write(slot, pack("<Q", slot))
    menu_items = {}
    heap = iter(range(0x3090000, 0x30f0000, 0x100))

    def add_action(_, key, index):
        if labels[key] in menu_items:
            raise AssertionError("duplicate menu action")
        menu_items[labels[key]] = index

    def lookup_action(_, key, out):
        if labels[key] not in menu_items:
            return 0
        u.mem_write(out, pack("<I", menu_items[labels[key]]))
        return 1
    u.mem_write(config_obj+0x1e3, bytes([ship]))
    u.mem_write(popup+0x30, pack("<2Q", ui, ui))
    u.mem_write(ui+0x28, pack("<Q", text))
    u.mem_write(label_slot, pack("<Q", label_slot))
    u.mem_write(callback_slot, pack("<Q", callback_slot))
    labels[label_slot] = button
    events = []
    callbacks = {}
    # Resolve only the delegates used by the first two entries of Awake's
    # state table and the update UI. No Bluetooth handler is emulated.
    targets = {callback_slot: callback_entry}
    for ref in (0x2c24db8, 0x2c25540, 0x2be3510, 0x2c34a08, 0x2b957b8, 0x2c15208):
        slot = rel[ref]
        index, = unpack_from("<i", meta, 1963264+56*delegates[slot]+24)
        targets[slot] = rel[rel[0x2b8df18]+8*index]
        u.mem_write(slot, pack("<Q", slot))
    begin, cancel = targets[rel[0x2b957b8]], targets[rel[0x2c15208]]
    if (begin, cancel) != (0x1a79df0, 0x1a7817c):
        raise ValueError("unexpected update actions")
    pairs, states = {}, {}

    def bind(delegate, instance, slot):
        if slot not in targets or instance != updater:
            raise AssertionError("unexpected UI target")
        callbacks[delegate] = targets[slot]

    def make_pair(pair, enter, leave):
        pairs[pair] = (callbacks[enter], callbacks[leave])

    def register(_, state, pair):
        states[state] = pairs[pair]

    def popup_setup(*_):
        delegate = u.reg_read(UC_ARM64_REG_X0+5)
        events.append(("Yes/No", callbacks[delegate]))

    def state_request(instance, state, _):
        # Record the requested state in the mock only. Never run the updater.
        if instance != updater:
            raise AssertionError("wrong instance")
        events.append(("request", state))
        u.mem_write(instance+24, pack("<I", state))

    def regex(_, label, expression):
        hits[match] = re.match(labels[expression], labels[label], re.IGNORECASE)
        return match

    # Model an already loaded nonempty update and the managed runtime only.
    # The actual parser, version comparison and decision run as ARM64 code.
    stubs = {
        0xeb4a88: lambda *_: 0,                          # metadata initialization
        0xa8607c: lambda _, p, __: not labels.get(p),   # String.IsNullOrEmpty
        0xc36dd8: lambda _, a, b: a == b,               # Unity object equality
        0xc3604c: lambda *_: asset,                      # asset name
        0xc45e40: lambda *_: asset,                      # nonempty asset text
        0xe360d8: lambda *_: 1,                          # populated image collection
        0xeeba2c: lambda *_: next(heap),                 # temporary managed objects
        0x1c94578: lambda *_: 0, 0x11b3570: lambda *_: 0,  # menu side effects
        0xcaf648: lambda *_: 0, 0xcb175c: add_action, 0xcb2984: lookup_action,
        0xc8fef0: lambda *_: 0, 0xe74e9c: bind, 0x205ac8c: make_pair, 0xc920c4: register,
        0xb99138: lambda *_: 0, 0xba2d5c: lambda *_: 0,   # visibility
        0xb9cf58: lambda *_: widget, 0x1390450: lambda *_: translated,
        0x8b5568: lambda *_: 0, 0xbb1f5c: lambda *_: 0, 0x1a584bc: lambda *_: 0,
        0x971aec: regex, 0x9699e4: lambda p, *_: hits[p] is not None,
        groups: lambda p, *_: p, 0x969aa0: lambda p, index, _: p if index == 1 else 0,
        0x967eac: lambda p, *_: p, 0xa38240: lambda _, p, __: int(hits[p].group(1)),
        0x7d56dc: lambda p, *_: p, 0x2209f64: bind,
        0x15cee5c: lambda *_: events.append("OK"),
        0x2209810: popup_setup,
        0x156e744: lambda _, s, __: events.append(labels[s]),
        0x1b0b1bc: lambda *_: 0,  # show panel
        0x1a77268: state_request,
    }

    def runtime(emu, address, size, _):
        if address == 0x11a3f70:  # FirmwareUpdateDisplay.DisplayPrompt
            if (emu.reg_read(UC_ARM64_REG_X0) != display or
                    callbacks[emu.reg_read(UC_ARM64_REG_X1)] != begin or
                    callbacks[emu.reg_read(UC_ARM64_REG_X0+2)] != cancel):
                raise AssertionError("unexpected prompt binding")
            events.append("DisplayPrompt")
        if address == 0xe74eac:  # Managed Action.Invoke on the display's saved delegate
            action_entry = callbacks[emu.reg_read(UC_ARM64_REG_X0)]
            if action_entry not in (begin, cancel):
                raise AssertionError("unexpected display callback")
            events.append("BeginUpdate" if action_entry == begin else "CancelUpdate")
            emu.reg_write(UC_ARM64_REG_X0, updater)
            emu.reg_write(UC_ARM64_REG_PC, action_entry)
            return
        if address == 0x1a7f6bc:
            if emu.reg_read(UC_ARM64_REG_X0) != updater:
                raise AssertionError("wrong Settings updater")
            events.append("ShowUpdatePrompt")
        if address in stubs:
            args = [emu.reg_read(UC_ARM64_REG_X0+i) for i in range(3)]
            emu.reg_write(UC_ARM64_REG_X0, int(stubs[address](*args) or 0))
            emu.reg_write(UC_ARM64_REG_PC, emu.reg_read(UC_ARM64_REG_LR))

    u.hook_add(UC_HOOK_CODE, runtime)

    def invoke(entry, instance, arg=0, stop=done):
        u.reg_write(UC_ARM64_REG_SP, 0x3040000)
        u.reg_write(UC_ARM64_REG_LR, done)
        u.reg_write(UC_ARM64_REG_X0, instance)
        u.reg_write(UC_ARM64_REG_X1, arg)
        u.emu_start(entry, stop, count=5000)
        if u.reg_read(UC_ARM64_REG_PC) != stop:
            raise AssertionError("emulated call failed to return")
        return u.reg_read(UC_ARM64_REG_X0)

    # Stop immediately after registration of the prompt handlers in Awake.
    invoke(0x1a78dd8, updater, stop=0x1a78f9c)
    if set(states) != {1, 3} or states[3][0] != 0x1a7c420:
        raise AssertionError(states)
    invoke(select, settings, unknown)
    if events or len(menu_items) != 7 or menu_items.get(action) != 4:
        raise AssertionError((events, menu_items))
    def exercise(label, expected, confirm):
        labels[current] = label
        decision = invoke(0x1a5a82c, obj, current)
        if decision != expected:
            raise AssertionError((apk, label, decision))
        # Supply a board version result. Run the scene's Select dispatch.
        u.mem_write(updater+0x61, bytes([decision]))
        u.mem_write(updater+24, pack("<I", 0))
        events.clear()
        callbacks.clear()
        invoke(select, settings, selected)
        expected_events = ["ShowUpdatePrompt"]
        if not decision:
            expected_events.extend([("Yes/No", callback_entry), "Update Anyway (DEBUG)"])
            if events != expected_events:
                raise AssertionError(events)
            invoke(events[1][1], updater)  # UI accepts the displayed option.
        expected_events.append(("request", 3))
        if events != expected_events:
            raise AssertionError(events)
        # The mock scheduler dispatches only the registered state-3 entry.
        # Run DisplayPrompt and its real Confirm or Dismiss method. Neither
        # the cancel state nor the update state is ever dispatched.
        invoke(states[3][0], updater)
        expected_events.extend(["DisplayPrompt", "localized text"])
        if events != expected_events:
            raise AssertionError(events)
        invoke(controls[b"Confirm" if confirm else b"Dismiss"], display)
        expected_events.extend(["BeginUpdate", ("request", 4)] if confirm else
                               ["CancelUpdate", ("request", 1)])
        if events != expected_events:
            raise AssertionError(events)

    for label, expected in (("C3410_CSR_GTR_PR02", True), (stock_revision, False),
                            ("C3410_CSR_GTR_PR04", False), ("C3410_CSR_GTR_GD01", False),
                            ("Golden", False), ("", False)):
        exercise(label, expected, False)
        exercise(label, expected, True)
        print(Path(apk).name, repr(label), "via", "normal" if expected else button,
              "Settings Select, display, cancel and begin requests captured")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Supply original 1.9.0 or Golden 1.2.7/1.2.8 APK paths.")
    for path in sys.argv[1:]:
        run(path)
