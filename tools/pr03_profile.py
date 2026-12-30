"""Private stock build inputs. No device data, arbitrary profiles or key export.

The four factory fields remain one Windows user-protected resource. Their
values have no separate use here. Only a complete, verified PR03 build can
be packaged. Do not put the resource in the repository or source ZIP.
"""
from hashlib import sha256
from pathlib import Path
import struct

from pr03_play import check_pr03, require
import pr03_data_control as data


# Word offsets and lengths in the CSR build 84 configuration schema.
FIELDS = (("bdaddr", 1, 3), ("user_keys", 8, 8),
          ("identity_root", 30, 8), ("encryption_root", 38, 8))
SLOTS = tuple(i for _, first, count in FIELDS for i in range(first, first+count))
# Seven fixed control tags from the independently verified SDK conversion
# of the stock build. Offsets, lengths and destinations are computed below.
CONTROL = 0xa347
TAGS = {0x9f84: 0x33ce, 0x2008: 0x9e52, 0x64be: 0x3fa2,
        0x6e63: 0x2792, 0x9950: 0x4316, 0x9fdc: 0xb77b}
DIGESTS = Path(__file__).with_name("pr03_functions.sha256")
MANIFEST = "81509966db46de9180b531177995940ea4c486d4c03d33e1f49f6c772a03e8f0"


def _apply_profile(path, config):
    import ctypes as ct
    from ctypes import wintypes
    require(tuple(i for i, v in enumerate(config) if v is None) == SLOTS
            and set(SLOTS) == data.OPAQUE and len(SLOTS) == 27, "wrong configuration fields")
    require(path.is_file(), "missing local PR03 factory profile")
    sealed = path.read_bytes()
    require(0 < len(sealed) <= 4096, "wrong protected profile size")

    class Blob(ct.Structure):
        _fields_ = [("length", wintypes.DWORD), ("address", ct.c_void_p)]

    unseal = ct.WinDLL("crypt32").CryptUnprotectData
    unseal.argtypes = [ct.POINTER(Blob), ct.c_void_p, ct.c_void_p, ct.c_void_p,
                       ct.c_void_p, wintypes.DWORD, ct.POINTER(Blob)]
    unseal.restype = wintypes.BOOL
    free = ct.WinDLL("kernel32").LocalFree
    free.argtypes = [ct.c_void_p]
    free.restype = ct.c_void_p
    buf = ct.create_string_buffer(sealed)
    source = Blob(len(sealed), ct.addressof(buf))
    opened = Blob()
    # CRYPTPROTECT_UI_FORBIDDEN. No prompts and no machine-wide fallback.
    require(unseal(ct.byref(source), None, None, None, None, 1, ct.byref(opened)),
            "profile unavailable for this Windows account or damaged")
    try:
        require(opened.length == 2*len(SLOTS), "wrong factory profile length")
        words = (ct.c_uint16 * len(SLOTS)).from_address(opened.address)
        for i, j in enumerate(SLOTS):
            config[j] = words[i]
    finally:
        ct.memset(opened.address, 0, opened.length)
        free(opened.address)


def checkpoints():
    raw = DIGESTS.read_text(encoding="ascii").encode("ascii")
    require(sha256(raw).hexdigest() == MANIFEST, "wrong PR03 function manifest")
    entries = {name: digest for digest, name in (line.split() for line in raw.decode().splitlines())}
    require(len(entries) == 371, "incomplete PR03 function manifest")
    return entries


def check_body(entries, name, body):
    require(entries.pop(name, None) == sha256(body).hexdigest(), name + " differs from stock")


def package(profile, definitions, program, order, transfer_hash):
    """Assemble the canonical text from linked sections, without opening a .img."""
    parts = {base: list(row) for base, row in definitions.items()}
    parts[0x2008] = program
    require(set(order) == set(parts) == set(TAGS) and len(order) == 6, "incorrect PR03 layout")
    _apply_profile(profile, parts[data.CONFIG])
    header = [CONTROL, len(order) << 8, 0x0f16]
    body = []
    for base in order:
        section = parts[base]
        offset = 2*(3 + 4*len(order) + len(body))
        header.extend([offset, base, len(section)*2, TAGS[base]])
        body.extend(section)
    words = header + body
    require(len(words) == 19088, "wrong package length")
    require(sha256(struct.pack("<19088H", *words)).hexdigest() == transfer_hash,
            "stock transfer mismatch, check the local profile and build inputs")
    text = "// Control Header\r\n" + "".join(
        f"@{2*i:06X}   {word:04X}\r\n" for i, word in enumerate(words))
    raw = text.encode("ascii")
    require(sha256(raw).hexdigest() == check_pr03.SHA256, "incorrect stock package")
    return raw
