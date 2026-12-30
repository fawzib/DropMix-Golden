"""Verify the Golden-only GATT tail. No PR03 input, SDK execution or device I/O."""
import argparse
from pathlib import Path
import re
import struct
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT/"firmware/golden_service.db"
HANDLES = {"GOLDEN_NFC":57, "GOLDEN_INVENTORY":59, "GOLDEN_WRITER":61}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def service_words(launcher=None):
    """Reconstruct the service from its UUIDs, properties and known A05 flags."""
    db = re.sub(r"\s", "", DB.read_text(encoding="ascii"))
    ids = re.findall(r"uuid:0x([0-9A-Fa-f]{32})\b",db)
    require(len(ids)==3 and db.count("primary_service{")==1 and
            db.count("characteristic{")==2 and db.count("value:0x00}")==2 and
            re.findall(r'name:"(\w+)"',db)==list(HANDLES) and
            re.findall(r"properties:\[([^]]+)\]",db)==["read","read,write"] and
            db.count("flags:[FLAG_IRQ,FLAG_DYNLEN]")==2, "unexpected Golden declarations")
    if launcher:
        for (field,source),uid in zip((("SERVICE","BoardCheck"),("REPORT","BoardCheck"),
                                       ("CONTROL","BoardWriter")),ids):
            code = (launcher/(source+".java")).read_text(encoding="utf-8")
            values = re.findall(r'\bUUID\s+'+field+r'\s*=\s*UUID\.fromString\("([^"]+)"\)',code)
            require(values==[str(UUID(uid))],f"Android {field} UUID mismatch")
    service,inventory,writer = [bytes.fromhex(u)[::-1] for u in ids]
    record = b"\x00\x10"+service
    for props,handle,uuid in ((2,59,inventory),(10,61,writer)):
        record += bytes([0x30,19,props,handle,0])+uuid+b"\0\xcc\x01\0\0"
    words = struct.unpack(">35H",record)
    generated = DB.with_suffix(".inc").read_text(encoding="ascii")
    require(tuple(int(v,16) for v in re.findall(r"0x([\da-f]{4})\b",generated))==words,
            "generated Golden service differs from declarations")
    return list(words)


def prefix(first=13):
    """Two neutral services plus 27 declaration/value pairs occupy handles 1..56."""
    def service(index,n):
        fields = ",\n".join(
            f'characteristic {{ uuid : 0x{0xa000+index*20+i:04X}, name : "ITEM_{index}_{i}", '
            'flags : FLAG_IRQ, properties : read, value : 0x00 }' for i in range(n))
        return f'primary_service {{uuid : 0x{0xf100+index:04X}, name : "STUB_{index}",\n'+fields+'\n}'
    return (service(1,first)+",\n"+service(2,27-first)+",\n").encode("ascii")


def compare(c,header,words):
    body = c.split("gattDatabase[] = {",1)[1].split("};",1)[0]
    raw = re.sub(r"/\*.*?\*/","",body,flags=re.S)
    tail = [int(v,16) for v in re.findall(r"\b0x([0-9a-fA-F]{4})\b",raw)][-35:]
    require(tail==words, "SDK service records differ")
    for name,handle in HANDLES.items():
        matches = re.findall(r"^#define\s+HANDLE_"+name+r"\s+\((0x[\da-fA-F]+)\)",header,re.M)
        require(len(matches)==1 and int(matches[0],16)==handle, "wrong SDK handle for "+name)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher",type=Path,help="Android launcher source directory")
    parser.add_argument("--input",type=Path,help="Create a new neutral .db input for the SDK")
    parser.add_argument("--compare",type=Path,nargs=2,metavar=("C","HEADER"),
                        help="Compare outputs from GattDBGen -u -3 golden.db")
    args = parser.parse_args()
    words = service_words(args.launcher)
    if args.input:
        with args.input.open("xb") as out:
            out.write(prefix()+DB.read_bytes())
    if args.compare:
        compare(*(p.read_text(encoding="latin1") for p in args.compare),words)
    print("Verified Golden service, 35 words, handles 57, 59 and 61.")
