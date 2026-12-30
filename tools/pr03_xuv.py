"""Rebuild and reload temporary CSR101x A05 XUV inputs for the packed replay.

Only the existing verified Settings asset and the in-process controller link
are inputs. The optional standalone stock control can invoke an installed SDK converter.
No bootloader merge, persistent image, external configuration or device I/O.
"""
from pathlib import Path
import re
import struct
from tempfile import TemporaryDirectory

from pr03_play import check_pr03, require


def original(apk, layout):
    """Preserve the three SDK regions opaquely, from the pinned APK alone."""
    text, regions = [], []
    check_pr03.verify(apk, stock_text=text, layout=regions)
    require(len(text)==1 and tuple(regions)==tuple(layout), "Settings layout changed")
    records = text[0].splitlines()[1:]
    words = [int(line.split()[1],16) for line in records]
    return {r.start:words[r.offset//2:(r.offset+r.length)//2] for r in regions}


def read_xuv(data, expected):
    """XUV advances by one word. The final Settings file advances by two bytes."""
    result = {}
    last = -1
    for line in data.splitlines():
        record = re.fullmatch(rb"@([0-9a-fA-F]{6}) +([0-9a-fA-F]{4})", line)
        if record is None:
            raise ValueError("invalid A05 XUV syntax")
        address = int(record[1],16)
        require(0x2000<=address<0xa000 and address>last, "invalid or repeated XUV address")
        result[address] = int(record[2],16)
        last = address
    require(len(result)==sum(map(len,expected.values())), "XUV count mismatch")
    loaded = {}
    for start, values in expected.items():
        loaded[start] = [result.get(i) for i in range(start,start+len(values))]
        require(loaded[start]==values, "XUV content or address mismatch")
    return loaded


def check_rejections(data, expected):
    first, rest = data.split(b"\n",1)
    changed = bytearray(data)
    pos = len(first.rstrip(b"\r"))-1
    changed[pos] = ord('1') if changed[pos]==ord('0') else ord('0')
    for bad in (rest, first+b"\n"+data, b"@000008   0000\n"+rest,
                b"@002008   0000x\n"+rest, changed):
        try:
            read_xuv(bad,expected)
        except ValueError:
            continue
        raise ValueError("accepted a malformed XUV input")


def convert(out, run, layout, parts, *, stock_probe=None):
    """Use the XAP binutils and the A05 SDK's separate objcopy steps."""
    store, program, constants, data, radio, lookup = layout
    names = {program.start:".text", constants.start:".rodata", data.start:".data",
             store.start:"CONFIG_STORE", radio.start:".radio", lookup.start:".lookup"}
    sections, script = [], ['OUTPUT_ARCH("xap2+")', "SECTIONS {"]
    last = 0x2000
    # One short-lived compiler directory. Never export intermediate stock
    # data, the configuration or the unqualified application as artifacts.
    with TemporaryDirectory(dir=out) as tmp:
        folder = Path(tmp)
        def file(name):
            return (folder/name).relative_to(out).as_posix()

        for start, values in sorted(parts.items()):
            name = names.get(start,".golden")
            require(last<=start and values and start+len(values)<=0xa000, "XUV input overlap")
            last = start+len(values)
            text = name==".text"
            address = start-0x2000 if text else start
            at = "AT(ADDR(.text)+0x80000000)" if text else ""
            flags = "ax" if text else "aw"
            raw = f"{start:04x}.bin"
            (folder/raw).write_bytes(struct.pack(f">{len(values)}H",*values))
            sections.append(f'.section {name},"{flags}"\n.incbin "{file(raw)}"\n')
            script.append(f"{name} {address:#x} : {at} {{ *({name}) }}")
        script.append("}")
        (folder/"ram.s").write_text("".join(sections),encoding="ascii")
        (folder/"ram.ld").write_text("\n".join(script)+"\n",encoding="ascii")
        run("as","-Axap2+","-o",file("ram.o"),file("ram.s"))
        run("ld","-T",file("ram.ld"),"-o",file("ram.elf"),file("ram.o"))
        require(not run("nm","-u",file("ram.elf")).strip(), "unresolved XUV section")
        run("objcopy","--change-section-address",".text+0x2000","--remove-section","CONFIG_STORE",
            "-O","xuv",file("ram.elf"),file("app.xuv"))
        run("objcopy","--only-section","CONFIG_STORE","-O","xuv",file("ram.elf"),file("app.fwnvs.xuv"))
        application = (folder/"app.xuv").read_bytes()
        config = (folder/"app.fwnvs.xuv").read_bytes()
        normal = dict(parts)
        config_words = {store.start:normal.pop(store.start)}
        result = read_xuv(application,normal)
        result.update(read_xuv(config,config_words))
        check_rejections(application,normal)
        check_rejections(config,config_words)
        if stock_probe is not None:
            stock_probe(folder)
    return result


def build_inputs(out, run, apk, layout, native, initial, first, block):
    """Compare stock and packed XUVs and return only re-parsed words for RAM."""
    store, program, constants, data, radio, lookup = layout
    stock = original(apk,layout)
    baseline = convert(out,run,layout,stock)
    require(baseline==stock and len(stock)==6, "original XUV comparison failed")
    require(data.end<first and first+len(block)==0x8eff and
            len(native)==constants.end-program.start and len(initial)==data.length//2 and
            native[program.length//2]==0 and native[program.length//2+1:]==stock[constants.start] and
            initial[281:]==stock[data.start][281:], "unexpected application layout")
    changed = {r.start:stock[r.start] for r in (store,radio,lookup)}
    changed.update({program.start:native, data.start:initial, first:block})
    loaded = convert(out,run,layout,changed)
    require(len(loaded)==6 and all(loaded[r.start]==baseline[r.start] for r in (store,radio,lookup)),
            "unexpected SDK data change")
    count = sum(map(len,loaded.values()))
    print("XAP objcopy verified original and packed application XUVs,",count-len(loaded[store.start]),
          "application words and",len(loaded[store.start]),"configuration words.")
    print("20 damaged XUV controls rejected. No EEPROM file or bootloader merge.")
    return loaded


def compare_update(candidate, expected):
    """Require all PR03 byte offsets and word values, without printing any."""
    lines = candidate.splitlines()
    # The SDK annotates the three control words and six four-word
    # descriptors. Settings retains only the first of the three comments.
    # Accept the annotated form at those exact boundaries only.
    if len(lines)==len(expected)+3:
        require(lines[4]==b"// Block Headers" and lines[29]==b"// Data Blocks",
                "unexpected SDK section markers")
        lines=lines[:4]+lines[5:29]+lines[30:]
    require(lines[:1]==[b"// Control Header"] and len(lines)==len(expected)+1,
            "stock SDK output has a different header or length")
    for index, line in enumerate(lines[1:]):
        field = re.fullmatch(rb"@([0-9a-fA-F]{6}) +([0-9a-fA-F]{4})",line)
        require(field is not None and int(field[1],16)==2*index and int(field[2],16)==expected[index],
                "stock SDK output differs at word "+str(index))


def delivered_regions(words, expected):
    """Require a complete six-range match. The fourth descriptor field stays opaque."""
    require(len(expected)==6 and len(words)>=27 and list(words[1:3])==[0x0600,0x0f16],
            "unexpected reference application header")
    loaded = {}
    pos = 27
    for i in range(3,27,4):
        offset, address, size = words[i:i+3]
        require(offset==2*pos and size>0 and not size%2 and address in expected and
                address not in loaded and size==2*len(expected[address]), "wrong region boundary")
        loaded[address] = list(words[pos:pos+size//2])
        pos += size//2
    require(pos==len(words) and loaded==expected, "delivery changed the SDK ranges")
    return loaded


def android_delivery(apk, sdk_output, layout, linked):
    """Feed verified, in-memory converter output through the ARM64 adapter.

    No file import or transmission. The consumer of these ranges is the XAP
    test CPU. Keep all three device configuration regions unchanged.
    """
    from test_update_transfer import replay_application
    stock = original(apk,layout)
    store, program, _, data, radio, lookup = layout
    require(all(linked.get(r.start)==stock[r.start] for r in (store,radio,lookup)) and
            program.start in linked and data.start in linked and len(linked)==6,
            "unexpected linked inputs")
    words = [int(line.split()[1],16) for line in sdk_output.splitlines() if line.startswith(b"@")]
    compare_update(sdk_output,words)
    delivered_regions(words,linked)
    require(words[3:6]==[store.offset,store.start,store.length], "unexpected configuration position")
    received = replay_application(apk, sdk_text=sdk_output.decode("ascii"), linked_words=words)
    # The managed adapter submits little-endian data, unlike the XUV text.
    return delivered_regions(struct.unpack(f"<{len(words)}H",received),linked)


def android_restore(apk, peer=None):
    """Use a fresh simulated game connection and the packaged PR03 asset."""
    from test_update_transfer import replay_application
    layout, text = [], []
    check_pr03.verify(apk,stock_text=text,layout=layout)
    received = replay_application(apk,peer=peer)
    words = struct.unpack("<19088H",received)
    compare_update(text[0].encode("ascii"),words)
    delivered_regions(words,original(apk,layout))
    print("All 19,088 stock words and six destinations matched after the simulated restore.")


def stock_check(apk, bins, generator=None):
    """Run the stock control only. Never use the generator on a modified application."""
    import os
    import subprocess

    text, layout = [], []
    check_pr03.verify(apk,stock_text=text,layout=layout)
    sample = text[0].encode("ascii")
    expected = [int(row.split()[1],16) for row in sample.splitlines()[1:]]
    require(len(expected)==19088 and expected[1:3]==[0x0600,0x0f16] and
            check_pr03.NVM_OFFSET==0x4100, "unexpected Settings EEPROM profile")
    compare_update(sample,expected)
    lines = sample.splitlines()
    annotated = lines[:4]+[b"// Block Headers"]+lines[4:28]+[b"// Data Blocks"]+lines[28:]
    compare_update(b"\r\n".join(annotated),expected)
    changed = lines[-1][:-1]+(b"1" if lines[-1][-1:] == b"0" else b"0")
    for damaged in (lines[:-1], lines[:3]+lines[2:3]+lines[4:], lines[:-1]+[changed],
                    annotated[:-1]+[changed], annotated[:4]+annotated[5:],
                    annotated[:4]+[b"// Data Blocks"]+annotated[5:],
                    annotated[:28]+[annotated[29],annotated[28]]+annotated[30:],
                    annotated[:29]+[b"// Unexpected"]+annotated[30:]):
        try:
            compare_update(b"\n".join(damaged),expected)
        except ValueError:
            continue
        raise ValueError("accepted a damaged SDK control")
    with TemporaryDirectory() as folder:
        out = Path(folder)

        def run(tool,*args):
            exe = bins/("xap2-"+tool+(".exe" if os.name=="nt" else ""))
            return subprocess.run([exe,*args],cwd=out,timeout=90,capture_output=True,
                                  text=True,check=True).stdout

        def check_generator(directory):
            # Match the SDK's EEPROM application rule. Use only the two
            # stock files in this temporary directory and no board access.
            if generator is None:
                return
            output = directory/"stock.img"
            require(not output.exists(), "pre-existing SDK output")
            # Test physical placement separately from the application file.
            # At byte zero even unmodified PR03 overlaps its settings.
            # Refuse a generator that accepts this or fails for another reason.
            args=[generator,"-e","-s","0x0f16","-i","app.xuv","-n","app.fwnvs.xuv"]
            refused=subprocess.run([*args,"-N0x4100","-o",output.name],cwd=directory,
                                   timeout=90,capture_output=True)
            diagnostic=(refused.stdout+refused.stderr).lower()
            require(refused.returncode!=0 and not output.exists() and
                    b"nvm store at 0x4100 overlaps" in diagnostic and b"0x0-0x951f" in diagnostic,
                    "SDK did not reject the known byte-zero overlap as expected")
            # Makefile.common.rules extracts the argument to -N from CS_FILE.
            # Settings has the embedded config XUV and no external CS_FILE.
            # This compares serialized stock words only. Never use the result
            # as a physical layout or a whole-device image.
            subprocess.run([*args,"-N","-o",output.name],cwd=directory,timeout=90,
                           capture_output=True,check=True)
            require(output.is_file() and output.stat().st_size<=2*len(sample),
                    "unexpected stock SDK output size")
            compare_update(output.read_bytes(),expected)

        inputs = original(apk,layout)
        delivered_regions(expected,inputs)
        # Independently test boundary and payload checks on the stock
        # fixture before trusting a round trip through Android.
        for index in (1,3,4,5,27,-1):
            trial = expected.copy()
            trial[index] ^= 1
            try:
                delivered_regions(trial,inputs)
            except ValueError:
                continue
            raise ValueError("damaged delivery accepted at word "+str(index))
        print("Six damaged delivery controls rejected.")
        require(convert(out,run,layout,inputs,stock_probe=check_generator)==inputs,
                "stock XUV mismatch")
    print("Verified 19,061 stock XUV words and the 19,088-word Settings control.")
    if generator is None:
        print("EEPROM conversion not run. No SDK generator supplied.")
    else:
        print("SDK refused the byte-zero overlap and reproduced every Settings PR03 address and word.")
        print("File comparison only. Loader placement and recovery remain unknown.")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Check stock PR03 conversion in a temporary directory.")
    parser.add_argument("apk",type=Path)
    parser.add_argument("--binutils",type=Path,required=True)
    parser.add_argument("--gennvsimage",type=Path,help="Trusted local CSR SDK EEPROM generator")
    args = parser.parse_args()
    stock_check(args.apk,args.binutils.resolve(strict=True),
                args.gennvsimage.resolve(strict=True) if args.gennvsimage else None)
