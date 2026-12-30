"""Rebuild the PR03 entry table and verify the A05 code before the GATT getter."""
from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

import pr03_io_control
from pr03_play import check_pr03, require
from xap_link import A05, INPUTS


def _a05(sdk, name):
    data = (sdk/A05/name).read_bytes()
    require(sha256(data).hexdigest() == INPUTS[A05+name], "unexpected A05 "+name)
    return data


def _sections(archive, base):
    # File offsets are for this exact archive only. XAP ELF32 stores section
    # sizes in bytes but symbol offsets and sizes in 16-bit words.
    require(archive[base:base+6] == b"\x7fELF\x01\x02", "expected big-endian A05 object")
    offset, = struct.unpack_from(">I", archive, base+32)
    stride, count, names = struct.unpack_from(">HHH", archive, base+46)
    require(stride == 40, "unexpected A05 section header size")
    headers = [struct.unpack_from(">10I", archive, base+offset+i*stride) for i in range(count)]
    result = {}
    for i, (name, kind, flags, address, pos, size, link, target, *_) in enumerate(headers):
        start = base + headers[names][4] + name
        label = archive[start:archive.index(b"\0", start)].decode("ascii")
        result[label] = (i, archive[base+pos:base+pos+size], link, target)
    return result


def _pointer(obj, field, section, symbol, address):
    """Apply the one R_XAP2_16 relocation to a PR03-specific section base."""
    _, reloc, link, target = obj[".rela"+field]
    index, contents, _, _ = obj[field]
    symtab, symbols, strings, _ = obj[".symtab"]
    names, text, _, _ = obj[".strtab"]
    offset, info, addend = struct.unpack(">IIi", reloc)
    require((link, target, strings, contents, offset, info & 255, addend) ==
            (symtab, index, names, b"\0\0", 0, 1, 0), "unexpected relocation for "+field)
    name, value, size, _, _, dest = struct.unpack_from(">IIIBBH", symbols, 16*(info >> 8))
    require(text[name:].split(b"\0", 1)[0] == symbol and dest == obj[section][0]
            and value == 0 and size*2 == len(obj[section][1]), "wrong target for "+field)
    return address + value + addend


def rebuild(sdk):
    """The PR03 link places ram_app_init at 0x3bf6 and its SDK table at 0x6f87."""
    archive = _a05(sdk, "libgatt_lib_ram.a")
    main = _sections(archive, 0x399aa)   # main_ram.o
    patch = _sections(archive, 0x486e0)  # sw_patch_ram.o
    aux = _sections(archive, 0x3b4f2)    # patch_baldrick.o
    require(aux[".hw_patch"][1] == pr03_io_control.rebuild()[:914],
            "embedded auxiliary program differs from A05 hardware patch")
    entry = _pointer(main, "RAM_APP_INIT", ".text.ram_app_init", b"ram_app_init", 0x3bf6)
    table = _pointer(patch, "FW_PATCH_TABLE", ".data.patch_table_data",
                     b"___libgatt_lib_db_4542", 0x6f87)
    return [entry, *struct.unpack(">6H", patch["FW_PATCH_BITMAP"][1]), table]


def verify_prefix(sdk, out, run):
    """Link unchanged SDK members for [0x2e5, 0x56d). run uses out as cwd."""
    archive = _a05(sdk, "libgatt_lib_ram.a")
    _a05(sdk, "rom_img.elf")
    script = _a05(sdk, "xap_ram_rom.ld").decode("ascii")
    registers = script[script.index("PROVIDE($XAP_AH"):script.index("SECTIONS")]
    # Object payload offsets in this exact archive, in PR03 link order.
    parts = (("sm_pair_auth.o", 0x10c36), ("sm_ram.o", 0x1296a),
             ("sm_div.o", 0x13b4a), ("patch_sm.o", 0x1412e),
             ("patch_sm_host_interface.o", 0x15b96), ("patch_sm_l2cap.o", 0x15fa2))
    with TemporaryDirectory(dir=out) as tmp:
        folder = Path(tmp)
        for name, base in parts:
            size = int(archive[base-12:base-2])  # ar member size in bytes
            require(archive[base-2:base+4] == b"`\n\x7fELF", "bad A05 member")
            (folder/name).write_bytes(archive[base:base+size])
        (folder/"prefix.ld").write_text('OUTPUT_ARCH("xap2+")\n'+registers+"""
SECTIONS {
 .text 0x2e5 : AT(0x800002e5) { KEEP(*(.text)) }
 .bss 0x658c : AT(0x658c) { *(.bss) }
 .common 0x6e5c : AT(0x6e5c) { *(COMMON) }
}
""", encoding="ascii")
        run("ld", "--gc-sections", "-T", folder/"prefix.ld",
            "--just-symbols="+str((sdk/A05/"rom_img.elf").resolve()),
            "-o", folder/"prefix.elf", *(folder/name for name, _ in parts))
        code = _sections((folder/"prefix.elf").read_bytes(), 0)[".text"][1]
        require(sha256(code).hexdigest() ==
                "783679ae8ecc8bd0541e80d721a3a3af3c65d982eb71d3e2bdf7ea575f4312cb",
                "linked A05 prefix differs from verified PR03")
        return list(struct.unpack(">648H", code))


def verify(apk, sdk):
    header = rebuild(sdk)

    def compare(region, data):
        require(region.start == 0x2008 and struct.pack(">8H", *header) == data[:16],
                "rebuilt header differs from verified PR03")

    check_pr03.verify(apk, observe=compare)
