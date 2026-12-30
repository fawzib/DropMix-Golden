"""Independent PR03 non-program data checks, using a local A05 SDK.

Never export the service database, configuration, SDK data or an image.
Only named data is generated. A None marks each word left to the original.
"""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import struct
from uuid import UUID

from pr03_play import check_pr03, require
from xap_link import A05, INPUTS

CONFIG, CONSTANTS, DATA, RADIO, LOOKUP = 0x9f84, 0x64be, 0x6e63, 0x9950, 0x9fdc
SIZES = {CONFIG:75, CONSTANTS:206, DATA:367, RADIO:820, LOOKUP:4}


# BRXL selects offsets relative to the instruction after the jump. Each
# tuple names the instruction and recovered destination labels in case order.
SWITCH = {
    0x64d1: (0x0642, [0x0643, 0x0650, 0x0656, 0x0663, 0x0670, 0x067d]),
    0x64d7: (0x0c1f, [0x0c84, 0x0c20, 0x0c20, 0x0c42, 0x0c4a, 0x0c84, 0x0c76, 0x0c7c, 0x0c7f]),
    0x64e6: (0x15d1, [0x15d2, 0x15e3, 0x15f7, 0x160b, 0x161f]),
    0x64eb: (0x1d3d, [0x1d3e, 0x1d5a, 0x1d42, 0x1d46, 0x1d4d, 0x1d54]),
    0x64f1: (0x1e7c, [0x1e7d, 0x1ea6, 0x1e83, 0x1e89, 0x1ea6, 0x1e99, 0x1e8e, 0x1ea6, 0x1ea0, 0x1e94]),
    0x64fb: (0x1f59, [0x1fee, 0x2032, 0x2003, 0x1f5a, 0x2032, 0x2007, 0x1fbd, 0x2032,
                      0x2032, 0x1f8c, 0x2032, 0x201c, 0x2032, 0x201c, 0x2032, 0x201c]),
    0x650b: (0x2171, [0x2172, 0x219c, 0x21ca, 0x21f6, 0x2221]),
    0x6510: (0x22ef, [0x22f0, 0x2315, 0x233a, 0x235e, 0x2382]),
    0x6515: (0x240a, [0x240b, 0x2426, 0x2441, 0x245c, 0x2477]),
    0x651a: (0x2539, [0x253a, 0x254f, 0x2564, 0x2579, 0x258e]),
    0x6529: (0x2d8e, [0x2d8f, 0x2e01, 0x2dd5, 0x2d9f, 0x2daa, 0x2db2, 0x2dba, 0x2dc1,
                      0x2dcb, 0x2dde, 0x2de6, 0x2dea, 0x2e01, 0x2e01, 0x2df5]),
    0x6538: (0x2e69, [0x2e6a, 0x2e6d, 0x2e84, 0x2e71, 0x2e84, 0x2e84,
                      0x2e84, 0x2e84, 0x2e84, 0x2e81, 0x2e77, 0x2e7c]),
}

# A05 library symbol suffix -> XAP program label in this fixed layout.
DESTINATIONS = {
    4630:0x393e, 4544:0x37e9, 4636:0x4259, 4635:0x4204, 4617:0x335c, 4570:0x3fea,
    4207:0x430d, 4590:0x0430, 4591:0x0387, 4676:0x4383, 4573:0x401a, 4594:0x03bc,
    4596:0x0421, 4658:0x3be3, 4595:0x04f5, 4592:0x0417, 4577:0x4026, 4695:0x4408,
    4616:0x3377, 4214:0x3e1f, 4673:0x431a, 4666:0x4274, 4678:0x4391, 4206:0x3afd,
    4208:0x3b1a, 4205:0x3bed, 4629:0x3921, 4618:0x380f, 4668:0x42c4, 4565:0x330b,
    4696:0x43d1, 4209:0x3b2b, 4671:0x42e8, 4709:0x4436, 4694:0x43ea, 4569:0x3fda,
    4579:0x41d4,
}

# Public settings in CSR's 75-word configuration layout, build 84. Pass
# through the four reserved groups unchanged in memory from the verified APK.
OPAQUE = frozenset((*range(1,4), *range(8,16), *range(30,46)))


def configuration():
    watchdog_ms, service_ms = 30000, 10000
    low_battery_mv = 4200
    return [
        84, *([None]*3), 32, 0, 0, 0, *([None]*8),
        4800, 0, 4, 63487, 16357, 65535, 16383, watchdog_ms, service_ms,
        0, 157, 15, 9, 10, *([None]*16),
        10, 32783, 18244, 2413, 2613, low_battery_mv,
        check_pr03.NVM_OFFSET, check_pr03.NVM_WORDS, 4096, 1,
        2000, 10000, 0, -200 & 0xffff, 90, -250 & 0xffff, 2813, 5, *([0]*10), 7,
    ]


def reference_file(reference, name):
    path = A05+name
    data = (Path(reference)/path).read_bytes()
    require(sha256(data).hexdigest()==INPUTS[path], "unexpected A05 input "+name)
    return data


def objects(blob):
    """Only the selected reference data sections are used, in memory."""
    require(blob[:8]==b"!<arch>\n", "unexpected archive")
    pos, strings = 8, b""
    while pos<len(blob):
        field = blob[pos:pos+16].decode("ascii").strip()
        size = int(blob[pos+48:pos+58])
        pos += 60
        if field=="//":
            strings = blob[pos:pos+size]
        elif field!="/":
            name = (strings[int(field[1:]):].split(b"/\n",1)[0].decode("ascii")
                    if field.startswith("/") else field.rstrip("/"))
            yield name, memoryview(blob)[pos:pos+size]
        pos += size+(size&1)


def sections(obj):
    require(obj[:6]==b"\x7fELF\x01\x02", "expected big-endian ELF32")
    pos, = struct.unpack_from(">I", obj, 32)
    step,count,index = struct.unpack_from(">HHH", obj, 46)
    require(step==40 and index<count, "unexpected A05 section directory")

    def header(i):
        return struct.unpack_from(">10I", obj, pos+step*i)

    start,size = header(index)[4:6]
    strings = bytes(obj[start:start+size])
    for i in range(count):
        name,kind,flags,addr,offset,size,*_ = header(i)
        if flags&4 or kind not in (1,2,3,4):
            continue
        # Section header sizes and offsets use bytes, unlike XAP relocations.
        yield strings[name:].split(b"\0",1)[0].decode("ascii"), obj[offset:offset+size]


def words(blob):
    return tuple(n for n, in struct.iter_unpack(">H",blob))


def service_definition():
    """Declare the public service schema, including word-aligned initial values.

    The packaged model, serial and hardware values are all the string zero.
    No live or personalized board information is read.
    """
    result = []
    handle = 1

    def service(uuid):
        nonlocal handle
        result.extend(words(bytes([0,len(uuid)])+uuid))
        handle += 1

    def field(uuid, properties=2, fmt=0xd4, value=b"", *, cccd=0x64, extra=True):
        nonlocal handle
        spec = len(uuid)+3+(0x40 if extra else 0)
        header = bytes([0x30,spec,properties,handle+1,0])+uuid+bytes([0,fmt,len(value)])
        result.extend(words(header))
        result.extend(words(value+bytes(len(value)&1)))
        handle += 2
        if properties&0x30:
            result.append(cccd<<8)
            handle += 1

    def short(n):
        return n.to_bytes(2,"little")

    def game(n):
        return UUID(f"{n:04x}cfd4-2730-4bb8-b160-502596e4c2fe").bytes[::-1]

    def update(n):
        return UUID(f"0000{n:04x}-d102-11e1-9b23-00025b00a5a5").bytes[::-1]

    service(short(0x1801))  # GATT
    field(short(0x2a05),0x22,0xd0,value=struct.pack('<HH',5,65535),extra=False)
    service(short(0x1800))  # GAP
    field(short(0x2a00),extra=False)
    field(short(0x2a01),fmt=0xd0,value=bytes(2),extra=False)
    field(short(0x2a04),fmt=0xd0,value=struct.pack('<4H',24,80,4,1000),extra=False)
    service(short(0x180a))  # Device Information
    field(short(0x2a29),fmt=0xd0,value=b"Hasbro")
    for number in (0x2a24,0x2a25,0x2a27):
        field(short(number),fmt=0xd0,value=b'0')
    field(short(0x2a26),fmt=0xd0,value=check_pr03.VERSION.encode("ascii"))
    service(short(0x180f))  # Battery
    field(short(0x2a19))
    service(short(0x1804))  # Tx Power
    field(short(0x2a07))
    service(game(1))
    field(game(2),10,0xc5,bytes(8))
    for number in (3,4):
        field(game(number),0x2a,0xc5,cccd=0x65)
    field(game(5),0x22,0xc4,bytes(1),cccd=0x65)
    for number,length in ((6,20),(7,20),(8,1)):
        field(game(number),8,0xc5,bytes(length),extra=False)
    service(update(0x1016))
    field(update(0x1013),10,0xc5,bytes(1))
    field(update(0x1018),8,0xc5,bytes(1),extra=False)
    field(update(0x1014),0x12,0xc4,bytes(20))
    field(update(0x1011),2,0xc0,bytes([6]),extra=False)
    require(handle==57 and len(result)==281, "unexpected service definition")
    return result


def definitions(reference):
    """Build fixed words with no APK argument. No program bytes are returned."""
    wanted = {"id_ram.o","slut.o","patch_halradiotrim.o",".romradiodata.o","sw_patch_ram.o"}
    lib = reference_file(reference,"libgatt_lib_ram.a")
    source = {name:dict(sections(obj)) for name,obj in objects(lib) if name in wanted}
    require(source.keys()==wanted, "incomplete SDK data archive")
    memory = reference_file(reference,"memory.cfg").decode("ascii")
    sizes = {n:int(v,16) for n,v in re.findall(r"^(\w+)\s*=\s*(0x[\da-fA-F]+);",memory,re.M)}
    require(sizes["DATA_CSTORE_START"]==CONFIG and
            sizes["DATA_RAM_END"]-sizes["PRESERVE_SIZE"]-sizes["SLT_SIZE"]==LOOKUP,
            "unexpected configuration or lookup location")
    rom = dict(sections(reference_file(reference,"rom_img.elf")))
    strings = bytes(rom[".strtab"])
    label, = (addr for index,addr,_,_,_,_ in struct.iter_unpack(">IIIBBH",rom[".symtab"])
              if strings.startswith(b"build_identifier_string\0",index))
    result = {base:[None]*size for base,size in SIZES.items()}

    def place(base, addr, values):
        row = result[base]
        index = addr-base
        require(0<=index<=len(row)-len(values) and
                all(old is None for old in row[index:index+len(values)]), "data region overlap")
        row[index:index+len(values)] = values

    def relocated(section, values):
        table = source["slut.o"]
        fixed = list(words(table[section]))
        offsets = [at for at,_,_ in struct.iter_unpack(">III",table[".rela"+section])]
        require(offsets==list(values), "unexpected SDK lookup relocations")
        for at in offsets:
            fixed[at] = values[at]
        return fixed

    # A05 memory geometry from the SDK and PR03's public NVM declaration.
    place(CONFIG,CONFIG,configuration())
    # The aligned radio area belongs to Bluetooth, not the contactless reader.
    reserved = sizes["RADIOBUFS_SIZE"]+sizes["WHITELIST_SIZE"]
    radio = words(source[".romradiodata.o"][".romradiodata"])
    require(len(radio)==sizes["RADIODATA_SIZE"] and reserved+len(radio)==SIZES[RADIO],
            "unexpected SDK radio layout")
    place(RADIO,RADIO,[0]*reserved+list(radio))

    # The SDK's final four constant tables and their two-way references.
    extended = CONSTANTS+SIZES[CONSTANTS]-9
    build = source["id_ram.o"]
    tag = (words(build[".rodata.ram_build_identifier_integer"])+
           words(build[".rodata.ram_build_identifier_string"]))
    identifier = extended-len(tag)
    power = words(source["patch_halradiotrim.o"][".rodata.tx_power_table"])
    place(CONSTANTS,identifier-len(power),power)
    place(CONSTANTS,identifier,tag)
    place(CONSTANTS,extended,relocated(".rodata.slut_extended",{6:identifier+1,7:label}))
    place(LOOKUP,LOOKUP,relocated("SLT",{1:identifier,2:CONFIG,3:extended}))

    # Mailboxes, five physical selector pins and public Bluetooth schema.
    # Addresses are corroborated by the application tests in pr03_bus.py.
    place(CONSTANTS,0x64be,[0,0,*map(ord,"0123456789ABCDEF"),0])
    place(CONSTANTS,0x64e0,[4,0,255,255])
    place(CONSTANTS,0x64e4,[0xe834,0xe828])
    for addr,(pc,targets) in SWITCH.items():
        place(CONSTANTS,addr,[dest-pc-1 for dest in targets])
    place(CONSTANTS,0x651f,[*range(1,6),*range(10,5,-1)])
    place(DATA,DATA,service_definition())
    place(DATA,0x6f7c,[0xe823,*range(21,26)])
    place(DATA,0x6f82,[1,0x9401,80,(-100)&0xffff,(-50)&0xffff])
    place(DATA,0x6fd1,[3000])
    # Relocate the named SDK data pointers at their original XAP addresses.
    patches = source["sw_patch_ram.o"]
    table = list(words(patches[".data.patch_table_data"]))
    offsets = [i for i,_,_ in struct.iter_unpack(">III",patches[".rela.data.patch_table_data"])]
    require(offsets==list(range(1,len(table),2)), "unexpected SDK data relocations")
    strings = bytes(patches[".strtab"])
    seen = set()
    for i,info,add in struct.iter_unpack(">IIi",patches[".rela.data.patch_table_data"]):
        name = struct.unpack_from(">I",patches[".symtab"],16*(info>>8))[0]
        symbol = strings[name:].split(b"\0",1)[0]
        match = re.fullmatch(rb"___libgatt_lib_db_(\d+)",symbol)
        require(match and info&255==1 and add==0, "unexpected patch table reference")
        key = int(match[1])
        seen.add(key)
        table[i] = DESTINATIONS[key]
    require(seen==DESTINATIONS.keys(), "missing library destinations")
    place(DATA,0x6f87,table)
    require({(base,i) for base,row in result.items() for i,v in enumerate(row) if v is None} ==
            {(CONFIG,i) for i in OPAQUE}, "unexpected configuration dependency")
    return {base:tuple(row) for base,row in result.items()}


def compare(parts, generated):
    """Reject mismatches before replacing any known words in a copy."""
    out = dict(parts)
    for base,sequence in generated.items():
        actual = parts[base]
        require(len(sequence)==len(actual)==SIZES[base], "data section length")
        out[base] = list(actual)
        for i,value in enumerate(sequence):
            if value is not None:
                require(actual[i]==value, f"independent data mismatch at {base+i:#06x}")
                out[base][i] = value
    return out


def substitute(stock, reference):
    return compare(stock,definitions(reference))


def check(apk, reference):
    generated = definitions(reference)
    text, layout = [], []
    check_pr03.verify(apk, stock_text=text, layout=layout)
    rows = text[0].splitlines()[1:]
    # Only read the words covered by independent definitions.
    original = {r.start:[int(rows[r.offset//2+i].split()[1],16) if value is not None else None
                         for i,value in enumerate(generated[r.start])]
                for r in layout if r.start in generated}
    require(compare(original,generated)==original, "data substitution changed stock")
    total = 0
    for base,values in generated.items():
        count = sum(v is not None for v in values)
        total += count
        print(f"{base:#06x}  {count}/{len(values)} words independently matched")
        # Confirm each named section can independently reject a changed word.
        changed = dict(original)
        changed[base] = list(original[base])
        changed[base][next(i for i,v in enumerate(values) if v is not None)] ^= 1
        try:
            compare(changed,generated)
        except ValueError as error:
            require("independent data mismatch" in str(error),"incorrect rejection")
        else:
            raise ValueError("changed data was accepted")
    print(f"{apk.name}: {total}/{sum(SIZES.values())} non-program words matched. Five negative controls passed.")
    print("Other data is opaque. No generated output file, hardware test or NFC settings inferred.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock-apk",type=Path,required=True)
    parser.add_argument("--reference",type=Path,required=True)
    options = parser.parse_args()
    check(options.stock_apk,options.reference)
