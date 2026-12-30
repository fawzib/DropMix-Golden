"""Read-only comparison and build label check for known DropMix packages.
No files are extracted or uploaded. This cannot test installation or restoration.
"""
from hashlib import sha256
from pathlib import Path
import re
from struct import iter_unpack, pack, unpack_from
import sys
from typing import NamedTuple
from uuid import UUID
from zipfile import BadZipFile, ZipFile

PREFIX = "assets/bin/Data/sharedassets0.assets.split"
NAME = b"C3410_CSR_PR03_update.img"
SIZE = 305427
SHA256 = "05e99d0952c2746ab6ee5a98972f66d8ed50bc680048dc4bee53d8893e936b78"
HEADER = pack("<I", len(NAME)) + NAME + bytes(-len(NAME) % 4) + pack("<I", SIZE)
VERSION = "C3410_CSR_GTR_PR03"
SDK_TAG = "bdkSDK2_6_1_275_16..."
METADATA = "assets/bin/Data/Managed/Metadata/global-metadata.dat"
APP_MARKERS = {
    b"Found Bootloader Service from Idle": "idle bootloader detection",
    b"Found Bootloader Service from SwitchToBootloader": "requested bootloader detection",
    b"Dropmix OTA": "OTA name",
}
# SLRC610 table 201 and CLRC663 table 269 specify the same 24 values.
ISO_V_DEFAULTS = bytes.fromhex("00 00 83 04 40 00 00 00 00 84 02 00 37 00 00 00 "
                               "00 1D 00 01 00 24 60 F0")


def inspect_reader(words):
    # Compare literal hardware labels and the common ISO 15693 default table.
    # An isolated product ID byte, an address or a selector cannot identify a chip.
    swapped = bytearray(len(words))
    swapped[::2], swapped[1::2] = words[1::2], words[::2]
    views = [words, swapped, words[::2], words[1::2]]
    names = sorted({m.group().decode("ascii") for view in views
                    for m in re.finditer(rb"SLRC610|CLRC663|MFRC63[01]|PN5[0-9]{2,3}|PN7[0-9]{3}",
                                         view.upper())})
    return names, any(ISO_V_DEFAULTS in view for view in views)


def updater_markers(data):
    # These two Unity v24 builds use (length, offset) entries. Compare whole
    # text literals. Do not infer that any code path has actually executed.
    if len(data) < 24:
        raise ValueError("short Unity metadata header")
    magic, version, table, size, strings, span = unpack_from("<6I", data)
    if (magic != 0xFAB11BAF or version != 24 or size % 8 or table < 24
            or table + size > strings or strings + span > len(data)):
        raise ValueError("unexpected Unity literal table")
    matches = set()
    for length, offset in iter_unpack("<II", data[table:table+size]):
        if offset + length > span:
            raise ValueError("invalid Unity literal range")
        if length <= 64:
            start = strings + offset
            value = data[start:start+length]
            if value in APP_MARKERS:
                matches.add(value)
    return [name for value, name in APP_MARKERS.items() if value in matches]


def settings_names(data):
    """Read named members in the two known v24 builds. No defaults or behavior inferred."""
    if len(data) < 272 or unpack_from("<II", data) != (0xFAB11BAF, 24):
        raise ValueError("unexpected Unity metadata header")

    def section(offset, stride):
        start, size = unpack_from("<II", data, offset)
        if start < 272 or size % stride or start + size > len(data):
            raise ValueError("invalid Unity metadata section")
        return data[start:start + size]

    strings = section(24, 1)
    methods, fields, types = section(48, 56), section(96, 16), section(160, 104)
    if (len(methods), len(fields), len(types)) != (4653320, 346432, 520416):
        raise ValueError("unrecognized Unity member layout")

    def name(table, pos):
        index, = unpack_from("<I", table, pos)
        end = strings.find(b"\0", index)
        if end < 0:
            raise ValueError("invalid Unity member name")
        return strings[index:end]

    found = []
    for p in range(0, len(types), 104):
        owner = name(types, p)
        if owner not in (b"Menu_Settings", b"FirmwareImage", b"OTAUpdateScript"):
            continue
        field, method = unpack_from("<ii", types, p + 48)
        nm, _, nf = unpack_from("<3H", types, p + 80)
        for table, stride, start, count in ((fields, 16, field, nf), (methods, 56, method, nm)):
            if count and (start < 0 or (start + count) * stride > len(table)):
                raise ValueError("invalid Unity member range")
            for j in range(start, start + count):
                if table is methods and unpack_from("<I", table, j * stride + 4)[0] != p // 104:
                    raise ValueError("inconsistent Unity method owner")
                member = name(table, j * stride)
                if member in (b"firmwareUpdateButton", b"IsLatestFirmwareVersionNewer",
                              b"ShouldUpdateFirmware", b"DebugForceUpdateOnFirstConnect"):
                    found.append((owner + b"." + member).decode("ascii"))
    return found


class Characteristic(NamedTuple):
    value: int
    uuid: str
    properties: int
    cccd: int
    firmware_revision: str


class Service(NamedTuple):
    handle: int
    uuid: str
    fields: tuple


class Region(NamedTuple):
    offset: int  # octets from the first packed item, excluding text addresses
    start: int   # XAP data-space words
    length: int  # octets

    @property
    def end(self):
        return self.start + self.length // 2


# Public NVM geometry in the 75-word application configuration. Offsets
# 52 and 53 are a byte address and a count of 16-bit words respectively.
# The next two settings corroborate the reference SDK layout. They do not
# identify the storage technology or the actual contents of the board.
NVM_OFFSET = 0x4100
NVM_WORDS = 128
REFERENCE_EEPROM = 512 * 1024 // 8


def contiguous_limit(capacity=REFERENCE_EEPROM):
    """Optimistic single-page ceiling. No assumption about loader placement."""
    end = NVM_OFFSET + 2 * NVM_WORDS
    if capacity < end:
        raise ValueError("settings exceed the assumed storage")
    return max(NVM_OFFSET, capacity - end)


def stock_layout(words):
    """Read only public load geometry. Never use this to construct an update.

    Six descriptors follow the initial six octets. The fourth field in each
    record is opaque. Require the specific PR03 destinations and known
    public anchors rather than interpreting another image as this build.
    """
    if len(words) != 38176:
        raise ValueError("unexpected PR03 packed size")
    regions = tuple(Region(*unpack_from(">HHH", words, pos)) for pos in range(6, 54, 8))
    offset = 54
    for region in regions:
        if (region.offset != offset or not region.length or region.length % 2 or
                region.end > 0xa000 or region.start < 0x2000):
            raise ValueError("invalid PR03 load range")
        offset += region.length
    ordered = sorted(regions, key=lambda region: region.start)
    if offset != len(words) or any(a.end > b.start for a, b in zip(ordered, ordered[1:])):
        raise ValueError("overlapping or incomplete PR03 load ranges")
    store, program, constants, data, radio, lookup = regions
    if (constants.start != 0x64be or data.start != 0x6e63 or
            (store.start, store.end, program.start, program.end + 1) !=
            (0x9f84, 0x9fcf, 0x2008, constants.start) or
            (constants.end, data.offset, data.end, radio.start, radio.end,
             lookup.start, lookup.end) != (0x658c, 0x8bd2, 0x6fd2, 0x9950, 0x9c84, 0x9fdc, 0x9fe0)):
        raise ValueError("unexpected A05 section boundaries")
    if unpack_from(">4H", words, store.offset + 2 * 52) != (NVM_OFFSET, NVM_WORDS, 4096, 1):
        raise ValueError("unexpected Settings PR03 NVM configuration")
    sdk, config, last = unpack_from(">3H", words, lookup.offset + 2)
    label = SDK_TAG.encode("utf-16-be")
    pos = constants.offset + (sdk + 1 - constants.start) * 2
    if (config != store.start or not constants.start <= sdk < last < constants.end or
            pos + len(label) > data.offset or words[pos:pos+len(label)] != label or
            VERSION.encode("ascii") not in words[data.offset:0x8e04]):
        raise ValueError("inconsistent PR03 section anchors")
    return regions


def stock_gatt(words):
    """Decode the PR03 public service declarations in record order.

    These positions are in the packed update data, not CPU addresses.
    Accept only the stock table. Return only the public firmware version
    from its value records. Do not expose any other stored data.
    """
    table = memoryview(words)[0x8bd2:0x8e04]
    cursor = 0
    handle = 1
    services = []

    def take(size):
        nonlocal cursor
        if cursor + size > len(table):
            raise ValueError("short PR03 GATT record")
        cursor += size
        return bytes(table[cursor-size:cursor])

    def identifier(size):
        value = take(size)[::-1]
        if size == 2:
            return "0000" + value.hex() + "-0000-1000-8000-00805f9b34fb"
        return str(UUID(bytes=value))

    while cursor < len(table):
        kind, size = take(2)
        if kind or size not in (2, 16):
            raise ValueError("invalid PR03 service declaration")
        start, service = handle, identifier(size)
        handle += 1
        fields = []
        while cursor < len(table) and table[cursor] == 0x30:
            _, spec, flags, lo, hi = take(5)
            if spec not in (5, 0x45, 0x13, 0x53) or lo + (hi << 8) != handle + 1:
                raise ValueError("invalid PR03 characteristic handle or width")
            uuid = identifier((spec & 0x1f) - 3)
            pad, fmt, length = take(3)
            if pad or fmt not in (0xc0, 0xc4, 0xc5, 0xd0, 0xd4):
                raise ValueError("unexpected PR03 value record")
            value = take(length + (length & 1))[:length]
            if lo==56 and (spec,flags,fmt,length,value)!=(0x13,2,0xc0,1,b"\x06"):
                raise ValueError("PR03 must retain the read-only application service version")
            revision = ""
            if uuid == "00002a26-0000-1000-8000-00805f9b34fb":
                revision = value.decode("ascii")
            handle += 2
            cccd = 0
            if flags & 0x30:
                if take(2) not in (b"\x64\0", b"\x65\0"):
                    raise ValueError("missing PR03 client configuration")
                cccd = handle
                handle += 1
            fields.append(Characteristic(lo + (hi << 8), uuid, flags, cccd, revision))
        services.append(Service(start, service, tuple(fields)))
    if (len(services) != 7 or sum(len(s.fields) for s in services) != 22
            or [c.firmware_revision for s in services for c in s.fields if c.firmware_revision] != [VERSION]
            or handle != 57 or sha256(table).hexdigest() !=
            "381e93749f4adf4e4513b95acff5c1e3d295a6ec639b7a2796e5141ddb2055b9"):
        raise ValueError("unexpected PR03 service table")
    return tuple(services)


def check_labels(asset, describe=False, profile=None, layout=None, observe=None, constants=None,
                 reader=None, database=None):
    # Inspect the packaged text in file order. No memory map or interpretation
    # of executable code is needed to compare these two public build labels.
    header, *lines = asset.splitlines()
    if header != b"// Control Header" or len(lines) != 19088:
        raise ValueError("unexpected PR03 record count or header")
    words = bytearray()
    previous = None
    for line in lines:
        record = re.fullmatch(rb"@([0-9a-fA-F]{6}) +([0-9a-fA-F]{4})", line)
        if not record:
            raise ValueError("unexpected PR03 word record")
        address = int(record[1], 16)
        if previous is not None and address != previous + 2:
            raise ValueError("expected consecutive PR03 word records")
        previous = address
        words.extend(bytes.fromhex(record[2].decode("ascii")))
    # Version is packed two letters per word. SDK uses a word per character.
    for label, encoding in [(VERSION, "ascii"), (SDK_TAG, "utf-16-be")]:
        if words.count(label.encode(encoding)) != 1:
            raise ValueError(f"missing or ambiguous build label {label}")
    sections = stock_layout(words)
    services = stock_gatt(words)
    if database is not None:
        # Pass directly to volatile replay RAM only after stock validation.
        # Keep all value records out of reports, artifacts and fixtures.
        region = sections[3]
        start = region.offset + (0x6e63-region.start)*2
        if (start, start+2*281) != (0x8bd2, 0x8e04):
            raise ValueError("PR03 application database moved")
        # No second direct address into this allocation may be used by
        # the compact linker experiment. Include all non-program regions
        # except the table itself. Opaque records are never emitted.
        for i,part in enumerate(sections):
            if i==1:
                continue
            first = part.offset + (562 if i==3 else 0)
            end = part.offset+part.length
            if any(0x6e63 <= int.from_bytes(words[j:j+2],"big") < 0x6f7c
                   for j in range(first,end,2)):
                raise ValueError("possible static reference to the PR03 database")
            if any(0x6598 <= int.from_bytes(words[j:j+2],"big") < 0x65d4
                   for j in range(part.offset,end,2)):
                raise ValueError("possible static reference to PR03 timer storage")
        # The last application word belongs to PR03. Preserve the entire
        # neighboring range in replay RAM instead of replacing it with a guard.
        fixed = sections[2]
        source = memoryview(words).toreadonly()
        database(source[start:start+2*281],
                 source[start+2*281:region.offset+region.length],
                 source[fixed.offset:fixed.offset+fixed.length])
    if observe is not None:
        # The offline SDK comparison receives just the verified program range.
        program = sections[1]
        observe(program, memoryview(words)[program.offset:program.offset+program.length].toreadonly())
    if constants is not None:
        region = sections[2]
        constants(region, memoryview(words)[region.offset:region.offset+region.length].toreadonly())
    if reader is not None:
        # Restrict the reader replay to the completion pointer and five selectors.
        region = sections[3]
        start = region.offset + (0x6f7c-region.start)*2
        reader(tuple(int.from_bytes(words[i:i+2], "big") for i in range(start, start+12, 2)))
    if layout is not None:
        layout.extend(sections)
    if profile is not None:
        profile.extend(services)
    if describe:
        print("PR03 database, seven services, 22 characteristics, five CCCDs, handles 1-56.")
        print("PR03 packed offsets in octets and destination ranges in 16-bit words (exclusive ends)")
        for section in sections:
            print(f"  {section.offset:04x} + {section.length:04x} -> {section.start:04x}..{section.end:04x}")
        for service in services[-2:]:
            print(f"Service {service.handle} {service.uuid} value handles",
                  [c.value for c in service.fields])
        names, defaults = inspect_reader(words)
        print(f"Contiguous word data {len(words)} bytes.")
        print(f"Application NVM {NVM_OFFSET:#06x}..{NVM_OFFSET+2*NVM_WORDS:#06x} bytes, end excluded.")
        print(f"Assuming one {REFERENCE_EEPROM}-byte EEPROM and an uninterrupted image,",
              f"at most {contiguous_limit()} bytes for the application before other reservations.")
        print("Literal reader labels", ", ".join(names) or "none found")
        print("Complete shared ISO 15693 default table", "present" if defaults else "absent")
    return len(lines)


def inventory(archive):
    """List comparable update payloads in recognized Android packages.

    Only inspect Unity text assets and archive member names. This cannot
    establish whether a loader exists or can run on the actual device.
    """
    import UnityPy

    root = "assets/bin/Data/"
    names = ("globalgamemanagers", "globalgamemanagers.assets", "level0",
             "sharedassets0.assets", "unity default resources")
    groups = {name: {} for name in names}
    possible = re.compile(r"PR03|C3410|firmware|bootloader|otau|\brecovery\b|"
                          r"\.(?:img|xuv|xiw|xip|dfu|hex)$", re.I)
    record = re.compile(rb"^@[0-9a-fA-F]{6} +[0-9a-fA-F]{4}\r?$", re.M)
    objects = texts = 0
    images = []
    with ZipFile(archive) as package:
        for info in package.infolist():
            if possible.search(info.filename):
                raise ValueError("additional firmware-like archive name needs review")
            key = info.filename.removeprefix(root)
            if key == info.filename or "/" in key or key == "boot.config" or not key:
                continue
            part = re.fullmatch(r"(.+)\.split([0-9]+)", key)
            base, index = (part[1], int(part[2])) if part else (key, 0)
            if base not in groups or index in groups[base]:
                raise ValueError("unexpected Unity data file or duplicate part")
            groups[base][index] = info
        for base, parts in groups.items():
            if (not parts or sorted(parts) != list(range(len(parts)))
                    or sum(x.file_size for x in parts.values()) > 256 * 1024 * 1024):
                raise ValueError("missing, non-contiguous or oversized Unity data")
            data = b"".join(package.read(parts[i]) for i in range(len(parts)))
            env = UnityPy.load(data)
            if not env.objects:
                raise ValueError("empty Unity file during inventory")
            objects += len(env.objects)
            for obj in env.objects:
                if obj.type.name != "TextAsset":
                    continue
                texts += 1
                asset = obj.read()
                raw = asset.m_Script
                if isinstance(raw, str):
                    raw = raw.encode("utf-8", "surrogateescape")
                if possible.search(asset.m_Name) or b"// Control Header" in raw or record.search(raw):
                    images.append((base, asset.m_Name, sha256(raw).hexdigest()))
            del env, data
    if images != [("sharedassets0.assets", NAME.decode("ascii"), SHA256)]:
        raise ValueError("missing or unexpected firmware candidate in Unity text assets")
    print(f"{Path(archive).name} surveyed {len(groups)} Unity files, {objects} objects and "
          f"{texts} text assets. Only PR03 matched the name or text format.")


def verify(archive, describe=False, show_app=False, profile=None, layout=None, observe=None, constants=None,
           reader=None, database=None, stock_text=None):
    # These APKs and the builder overlay can place the same Unity TextAsset
    # in different chunks. A header or payload may straddle a chunk boundary.
    with ZipFile(archive) as package:
        tail = b""
        previous = -2
        count = 0
        chunks = sorted((int(n[len(PREFIX):]), n) for n in package.namelist()
                        if n.startswith(PREFIX) and n[len(PREFIX):].isdigit())
        for number, name in chunks:
            if number != previous + 1:
                tail = b""
            previous = number
            if package.getinfo(name).file_size > 1048576:
                raise ValueError("unexpected Unity chunk size")
            data = tail + package.read(name)
            pos = data.find(HEADER)
            while pos != -1:
                start = pos + len(HEADER)
                if start + SIZE <= len(data):
                    asset = data[start:start + SIZE]
                    if sha256(asset).hexdigest() != SHA256:
                        raise ValueError("unexpected PR03 content")
                    decoded = []
                    sections = []
                    record_count = check_labels(asset, describe, decoded, sections, observe, constants, reader, database)
                    count += 1
                pos = data.find(HEADER, pos + 1)
            tail = data[-(len(HEADER) + SIZE - 1):]
        if count != 1:
            raise ValueError("expected one complete PR03 reference")
        if show_app and METADATA in package.namelist():
            if package.getinfo(METADATA).file_size > 32 * 1024 * 1024:
                raise ValueError("unexpected Unity metadata size")
            app = package.read(METADATA)
            found = updater_markers(app)
            print("App metadata contains", ", ".join(found) or "no matching updater labels")
            print("Member names only", ", ".join(settings_names(app)) or "none found")
        if profile is not None:
            profile.extend(decoded)
        if layout is not None:
            layout.extend(sections)
        if stock_text is not None:
            stock_text.append(asset.decode("ascii"))
        return record_count


if __name__ == "__main__":
    survey = sys.argv[1:2] == ["--inventory"]
    files = sys.argv[2:] if survey else sys.argv[1:]
    if not files or (survey and any(Path(f).suffix.lower() != ".apk" for f in files)):
        sys.exit("Usage: python check_pr03.py [--inventory] ORIGINAL.apk [GOLDEN.apk]\n"
                 "Omit --inventory when comparing builder overlays.")
    for i, arg in enumerate(files):
        try:
            records = verify(arg, describe=i == 0, show_app=True)
            if survey:
                inventory(arg)
        except ImportError:
            sys.exit("The optional inventory needs UnityPy. See PR03.md.")
        except (OSError, BadZipFile, ValueError) as error:
            sys.exit(f"{Path(arg).name} failed the asset comparison. {error}")
        print(f"{Path(arg).name} matches the {SIZE}-byte PR03 reference ({records} words).")
    print(f"Verified board version label {VERSION} and SDK label {SDK_TAG}")
    print(f"Asset SHA-256 {SHA256}")
    print("This offline check cannot establish bootloader entry or a successful restore.")
