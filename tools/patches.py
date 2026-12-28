"""DropMix 1.9.0 (Android version code 21) only. Validate the APK first."""
import xml.etree.ElementTree as ET
from pathlib import Path

PACKAGE = "com.hasbro.dropmix"
ACTIVITY = "com.harmonixmusic.dropmix.DropmixActivity"
LAUNCHER = PACKAGE + ".preservation.Prepare"
NS = "http://schemas.android.com/apk/res/android"
ET.register_namespace("android", NS)


def attr(name):
    return f"{{{NS}}}{name}"


def patch_manifest(path):
    tree = ET.parse(path)
    root = tree.getroot()
    if root.get("package") != PACKAGE:
        raise ValueError("Expected com.hasbro.dropmix.")
    root.set(attr("installLocation"), "internalOnly")
    for item in root.findall("uses-permission"):
        if item.get(attr("name")).split(".")[-1] in {
            "GET_ACCOUNTS", "READ_PHONE_STATE", "WRITE_EXTERNAL_STORAGE", "READ_EXTERNAL_STORAGE"
        }:
            root.remove(item)
    app = root.find("application")
    for name, value in (("pageSizeCompat", "enabled"), ("extractNativeLibs", "true"),
                        ("allowBackup", "false")):
        app.set(attr(name), value)
    main = next(a for a in app.findall("activity") if a.get(attr("name")) == ACTIVITY)
    main.set(attr("exported"), "true")  # Keep original VIEW intent filters.
    main.set(attr("launchMode"), "singleTop")
    setup = ET.Element("activity", {
        attr("name"): LAUNCHER, attr("exported"): "true",
        attr("screenOrientation"): "sensorLandscape",
        attr("configChanges"): main.get(attr("configChanges")), attr("launchMode"): "singleTop",
    })
    filters = [f for f in main.findall("intent-filter")
               if f.find("action").get(attr("name")) == "android.intent.action.MAIN"]
    if len(filters) != 1:
        raise ValueError("Unexpected launcher layout.")
    main.remove(filters[0])
    setup.append(filters[0])
    app.insert(0, setup)
    for receiver in app.findall("receiver"):
        if receiver.find("intent-filter") is not None and attr("exported") not in receiver.attrib:
            receiver.set(attr("exported"), "true")
    ET.SubElement(app, "uses-library", {attr("name"): "org.apache.http.legacy", attr("required"): "false"})
    tree.write(path, encoding="utf-8", xml_declaration=True)


# ServiceConnection adaptation from SulidSanke/PlayLink_Patch
# patch_android.py at ca9baa582f4c4c5b735dc7a5c30c0e5b66fd38f1
SERVICE_CONNECTION = """    # Newer Android versions may dispatch a three-argument ServiceConnection
    # callback that legacy Unity's native JNIBridge cannot resolve. Redirect it
    # through the original two-argument callback understood by the game.
    invoke-virtual {p2}, Ljava/lang/reflect/Method;->getDeclaringClass()Ljava/lang/Class;

    move-result-object v0

    const-class v4, Landroid/content/ServiceConnection;

    if-ne v0, v4, :playlink_service_connection_normal

    invoke-virtual {p2}, Ljava/lang/reflect/Method;->getName()Ljava/lang/String;

    move-result-object v0

    const-string v4, "onServiceConnected"

    invoke-virtual {v4, v0}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v0

    if-eqz v0, :playlink_service_connection_normal

    invoke-virtual {p2}, Ljava/lang/reflect/Method;->getParameterTypes()[Ljava/lang/Class;

    move-result-object v0

    array-length v0, v0

    const/4 v4, 0x3

    if-ne v0, v4, :playlink_service_connection_normal

    check-cast p1, Landroid/content/ServiceConnection;

    const/4 v0, 0x0

    aget-object v4, p3, v0

    check-cast v4, Landroid/content/ComponentName;

    const/4 v0, 0x1

    aget-object v5, p3, v0

    check-cast v5, Landroid/os/IBinder;

    invoke-interface {p1, v4, v5}, Landroid/content/ServiceConnection;->onServiceConnected(Landroid/content/ComponentName;Landroid/os/IBinder;)V

    const/4 v0, 0x0

    monitor-exit v1

    goto :goto_0

    :playlink_service_connection_normal
"""


def replace_once(source, anchor, replacement):
    if source.count(anchor) != 1:
        raise ValueError(f"Expected one patch site for {anchor[:48]!r}.")
    return source.replace(anchor, replacement, 1)


def patch_java(game):
    bridge = game / "smali/bitter/jnibridge/JNIBridge$a.smali"
    text = bridge.read_text(encoding="utf-8")
    start = text.index(".method public final invoke(")
    end = text.index(".end method", start)
    anchor = "    :cond_0\n"
    method = replace_once(text[start:end], anchor, anchor + SERVICE_CONNECTION)
    bridge.write_text(text[:start] + method + text[end:], encoding="utf-8")
    # Legacy Unity asks for every dangerous permission, including permissions
    # Android added implicitly. Keep foreground location for BLE discovery.
    perms = game / "smali/com/unity3d/player/f.smali"
    anchor = "    :cond_5\n    invoke-virtual {p1, v5}, Landroid/app/Activity;->checkCallingOrSelfPermission"
    replacement = """    :cond_5
    const-string v6, "android.permission.ACCESS_BACKGROUND_LOCATION"

    invoke-virtual {v6, v5}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v6

    if-nez v6, :cond_4

    invoke-virtual {p1, v5}, Landroid/app/Activity;->checkCallingOrSelfPermission"""
    perms.write_text(replace_once(perms.read_text(encoding="utf-8"), anchor, replacement),
                     encoding="utf-8")


def replace_bytes(data, offset, before, after):
    old, new = bytes.fromhex(before), bytes.fromhex(after)
    if len(old) != len(new) or data[offset:offset + len(old)] != old:
        raise ValueError(f"Unexpected native code at {offset:#x}.")
    data[offset:offset + len(old)] = new


def patch_unity(data):
    table = Path(__file__).resolve().parents[1] / "builder/unity-arm64.tsv"
    for row in table.read_text(encoding="utf-8").splitlines():
        if not row.startswith("#"):
            offset, before, after = row.split("\t")
            replace_bytes(data, int(offset, 16), before, after)


def patch_native(lib):
    unity = lib / "arm64-v8a/libunity.so"
    data = bytearray(unity.read_bytes())
    patch_unity(data)
    unity.write_bytes(data)

    # FMOD checks bit 4 like ARMv7. The bundled ARM64 detector reports ASIMD
    # at bit 1. Keep the conditional branch and use the ARM64 feature bit.
    fmod = lib / "arm64-v8a/libfmod.so"
    data = bytearray(fmod.read_bytes())
    replace_bytes(data, 0xDBE98, "d57b0094a0002037e003132a", "d57b0094a0000837e003132a")
    fmod.write_bytes(data)

    # PlayGamesClientFactory.GetPlatformPlayGamesClient: NOP the branch to
    # AndroidClient so the plugin's DummyClient completes sign-in as signed out.
    for abi, offset, branch, nop in (
        ("arm64-v8a", 0x151C8E4, "40020036", "1f2003d5"),
        ("armeabi-v7a", 0x12AC208, "1200001a", "00f020e3"),
    ):
        il2cpp = lib / abi / "libil2cpp.so"
        data = bytearray(il2cpp.read_bytes())
        replace_bytes(data, offset, branch, nop)
        il2cpp.write_bytes(data)


def patch_fonts(folder):
    import UnityPy
    from UnityPy.enums import TextureFormat
    prefix = "sharedassets0.assets.split"
    count = len(list(folder.glob(prefix + "*")))
    parts = [folder / (prefix + str(n)) for n in range(count)]
    env = UnityPy.load(b"".join(p.read_bytes() for p in parts))
    original = {}
    for obj in env.objects:
        if obj.type.name != "Texture2D":
            continue
        t = obj.read()
        if not t.m_Name.endswith(" Atlas"):
            continue
        alpha = bytes(t.image_data)
        if (t.m_TextureFormat != TextureFormat.Alpha8 or t.m_MipCount != 1 or
                len(alpha) != t.m_Width * t.m_Height):
            raise ValueError(f"Unexpected format for {t.m_Name}.")
        original[obj.path_id] = alpha
        pixels = bytearray(b"\xff") * (4 * len(alpha))
        pixels[3::4] = alpha
        t.image_data = bytes(pixels)
        t.m_TextureFormat = int(TextureFormat.RGBA32)
        t.m_CompleteImageSize = len(pixels)
        t.save()
    if len(original) != 9:
        raise ValueError(f"Expected nine font atlases. Found {len(original)}.")
    buf = env.file.save()
    check = UnityPy.load(buf)
    if set(check.file.objects) != set(env.file.objects):
        raise ValueError("Unity object list changed.")
    for obj in check.objects:
        if obj.path_id in original:
            t = obj.read()
            if t.m_TextureFormat != TextureFormat.RGBA32 or bytes(t.image_data)[3::4] != original[obj.path_id]:
                raise ValueError(f"Glyph check failed for {t.m_Name}.")
        elif obj.get_raw_data() != env.file.objects[obj.path_id].get_raw_data():
            raise ValueError(f"Unexpected change to Unity object {obj.path_id}.")
    chunk = 1 << 20
    for n, pos in enumerate(range(0, len(buf), chunk)):
        (folder / f"{prefix}{n}").write_bytes(buf[pos:pos + chunk])
    for obsolete in parts[(len(buf) + chunk - 1) // chunk:]:
        obsolete.unlink()
    print("Verified 9 font atlases and all remaining Unity objects.")
