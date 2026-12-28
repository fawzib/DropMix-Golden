"""Download only pinned development tools. Never fetch game content."""
import hashlib
import os
import platform
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache" / "tools"
WIN = os.name == "nt"
EXE = ".exe" if WIN else ""
JDK = "https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.21.1%2B2/"
ANDROID = "https://dl.google.com/android/repository/"
PLAYLINK = "ca9baa582f4c4c5b735dc7a5c30c0e5b66fd38f1"
FILES = {
    "7zip": ("https://github.com/ip7z/7zip/releases/download/26.06/7z2606-linux-x64.tar.xz",
             "2b539cf067b2ad48e1baa5093dbaa8818b73542d1222a0ffde9dc5f2922ea62e"),
    "jdk": (
        (JDK + "OpenJDK17U-jdk_x64_windows_hotspot_17.0.21.1_2.zip",
         "eafba0944f777abdc74d5aad16049c9b5a1275b6ce99e2939ba9f7f3e6f08c87") if WIN else
        (JDK + "OpenJDK17U-jdk_x64_linux_hotspot_17.0.21.1_2.tar.gz",
         "0b0ac5eab6db6abaec68c9913bcddb31321e5da411c45073d520d9c125e6f7b4")
    ),
    "build-tools": (
        (ANDROID + "build-tools_r36_windows.zip",
         "aa1095cb14d83e483818a748a2c06faaeb8e601561b06a356a119a1b2ca280d3") if WIN else
        (ANDROID + "build-tools_r36_linux.zip",
         "5d9ac77fb6ff43d9da518a337b4fcf8f9097113df531d99ccefe80ef7ce8250b")
    ),
    "platform": (ANDROID + "platform-36_r02.zip",
                 "37607369a28c5b640b3a7998868d45898ebcb777565a0e85f9acf36f29631d2e"),
    "apktool": ("https://github.com/iBotPeaches/Apktool/releases/download/v3.0.3/apktool_3.0.3.jar",
                "dbf930b076c6b9be08d57c449cacefc3bdd6b71ebd59b3066fc0e1f5b14f9423"),
    "bridge": (f"https://raw.githubusercontent.com/SulidSanke/PlayLink_Patch/{PLAYLINK}/patch_android.py",
               "1ae88a8b5799312719a4a9202f448d9f4c1456a3f9ea0a886b29ebeb846c6718"),
}


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def run(*args, **kwargs):
    subprocess.run([str(a) for a in args], check=True, **kwargs)


def fetch(name):
    url, digest = FILES[name]
    path = CACHE / url.rsplit("/", 1)[1]
    if path.is_file() and sha256(path) == digest:
        return path
    print(f"Downloading {name}...")
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        part = Path(tmp) / "download"
        run("curl.exe" if WIN else "curl", "-q", "-fLSs", "--retry", "3",
            "--connect-timeout", "30", "--proto", "=https", "-o", part, url)
        if sha256(part) != digest:
            raise ValueError(f"Checksum mismatch for {name}. Check your network and retry.")
        part.replace(path)
    return path


def unpacker(work):
    if WIN:
        return ["tar.exe", "-xf"]
    with tarfile.open(fetch("7zip")) as t:
        t.extract("7zz", path=work, filter="data")
    exe = work / "7zz"
    exe.chmod(0o755)
    return [exe, "x", "-y", "-bd"]


def extract(name):
    """Always unpack from a verified tool archive into a versioned directory."""
    archive = fetch(name)
    folder = CACHE / (name + "-" + FILES[name][1][:12])
    if not folder.exists():
        with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
            if archive.suffix == ".zip":
                with zipfile.ZipFile(archive) as z:
                    z.extractall(tmp)
            else:
                with tarfile.open(archive) as t:
                    t.extractall(tmp, filter="data")
            roots = list(Path(tmp).iterdir())
            if len(roots) != 1 or not roots[0].is_dir():
                raise ValueError(f"Unexpected {name} archive layout.")
            roots[0].rename(folder)
    return folder


class Android:
    def __init__(self, work):
        if platform.system() not in ("Windows", "Linux") or platform.machine().lower() not in ("amd64", "x86_64"):
            raise ValueError("This builder requires x86-64 Windows or Linux.")
        CACHE.mkdir(parents=True, exist_ok=True)
        self.work = work
        self.bin = extract("jdk") / "bin"
        self.java = self.bin / ("java" + EXE)
        self.tools = extract("build-tools")
        self.jar = extract("platform") / "android.jar"
        self.apktool = fetch("apktool")
        self.bridge = fetch("bridge")
        self.align = self.tools / ("zipalign" + EXE)
        self.aapt = self.tools / ("aapt2" + EXE)
        if not WIN:
            for exe in (self.align, self.aapt):
                exe.chmod(0o755)
        self.signer = [self.java, "-Xmx640m", "-jar", self.tools / "lib/apksigner.jar"]

    def compile_launcher(self):
        classes = self.work / "classes"
        dex = self.work / "dex"
        classes.mkdir()
        dex.mkdir()
        run(self.bin / ("javac" + EXE), "-encoding", "UTF-8", "--release", "8",
            "-classpath", self.jar, "-d", classes, ROOT / "launcher/Prepare.java")
        jar = self.work / "launcher.jar"
        run(self.bin / ("jar" + EXE), "cf", jar, "-C", classes, ".")
        run(self.java, "-cp", self.tools / "lib/d8.jar", "com.android.tools.r8.D8",
            "--min-api", "21", "--lib", self.jar, "--output", dex, jar)
        return dex / "classes.dex"

    def sign(self, apk, keys):
        import secrets
        keys.mkdir(mode=0o700, parents=True, exist_ok=True)
        password = keys / "signing.password"
        store = keys / "preservation.p12"
        if store.exists() and not password.is_file():
            raise ValueError("Restore signing.password from your key backup before building.")
        if not password.exists():
            with password.open("x", encoding="ascii") as f:
                f.write(secrets.token_urlsafe(32))
        env = dict(os.environ, DROP_KEY_PASS=password.read_text(encoding="ascii").strip())
        if not store.exists():
            print("Creating local signing key. Back up the private keys folder.")
            run(self.bin / ("keytool" + EXE), "-genkeypair", "-keystore", store,
                "-storepass:env", "DROP_KEY_PASS", "-alias", "preservation", "-keyalg",
                "RSA", "-keysize", "3072", "-validity", "10000", "-dname",
                "CN=Local DropMix Preservation", env=env)
        aligned = self.work / "aligned.apk"
        signed = self.work / "signed.apk"
        run(self.align, "-f", "-P", "16", "4", apk, aligned)
        run(*self.signer, "sign", "--ks", store, "--ks-pass", "env:DROP_KEY_PASS",
            "--v4-signing-enabled", "false", "--out", signed, aligned, env=env)
        run(*self.signer, "verify", "--verbose", signed)
        run(self.align, "-c", "-P", "16", "4", signed)
        return signed
