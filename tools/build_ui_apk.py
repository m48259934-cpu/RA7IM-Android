#!/usr/bin/env python3
"""Build the current React + Android app and verify its bundled offline model."""
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile
import hashlib
import getpass
import os
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
WEB_ROOT = ROOT / "ra7im-web"
WEB_DIST = WEB_ROOT / "dist"
ANDROID_ASSETS = ROOT / "app" / "src" / "main" / "assets"
WEB_ASSETS = ANDROID_ASSETS / "web"
MODEL = ANDROID_ASSETS / "models" / "ggml-tiny.bin"
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.bin?download=true"
MODEL_SHA1 = "bd577a113a864445d4c299885e0cb97d4ba92b5f"
MIN_APK_BYTES = 60 * 1024 * 1024
KEYSTORE = ROOT / "tools" / "ra7im-test.keystore"
APK = ROOT / "app" / "build" / "outputs" / "apk" / "release" / "app-release.apk"


def require_tool(name):
    if not shutil.which(name):
        raise SystemExit(f"ERROR: {name} is not installed. Install it before building RA7IM.")


def run(command, cwd=ROOT, env=None):
    print("+", " ".join(map(str, command)), flush=True)
    subprocess.run(command, cwd=cwd, check=True, env=env)


def sha1_file(path):
    digest = hashlib.sha1()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_model():
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    if MODEL.is_file() and MODEL.stat().st_size >= 70 * 1024 * 1024:
        if sha1_file(MODEL) == MODEL_SHA1:
            print(f"Verified cached Whisper model: {MODEL}", flush=True)
            return

    temporary = MODEL.with_suffix(".bin.part")
    request = Request(MODEL_URL, headers={"User-Agent": "RA7IM-Android-Builder"})
    print("Downloading the 75 MiB multilingual Whisper model...", flush=True)
    digest = hashlib.sha1()
    try:
        with urlopen(request, timeout=90) as response, temporary.open("wb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
                digest.update(chunk)
        if digest.hexdigest() != MODEL_SHA1:
            raise SystemExit("ERROR: Whisper model checksum mismatch; refusing to build.")
        if temporary.stat().st_size < 70 * 1024 * 1024:
            raise SystemExit("ERROR: downloaded Whisper model is incomplete.")
        temporary.replace(MODEL)
    finally:
        if temporary.exists():
            temporary.unlink()


def verify_apk(path):
    if not path.is_file():
        raise SystemExit(f"ERROR: APK was not produced: {path}")
    size = path.stat().st_size
    print(f"APK_BYTES={size}", flush=True)
    print(f"APK_MIB={size / 1048576:.2f}", flush=True)
    if size < MIN_APK_BYTES:
        raise SystemExit("ERROR: APK is below the required 60 MiB minimum.")

    required = {
        "assets/web/index.html",
        "assets/models/ggml-tiny.bin",
        "assets/licenses/OPENAI-WHISPER-MIT.txt",
        "lib/arm64-v8a/libwhisper.so",
    }
    with ZipFile(path) as archive:
        names = set(archive.namelist())
        missing = sorted(required - names)
        if missing:
            raise SystemExit("ERROR: APK is missing required bundled components: " + ", ".join(missing))
        digest = hashlib.sha1()
        with archive.open("assets/models/ggml-tiny.bin") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != MODEL_SHA1:
            raise SystemExit("ERROR: model inside APK failed SHA-1 verification.")

    require_tool("apksigner")
    run(["apksigner", "verify", "--verbose", str(path)])


def main():
    for tool in ("npm", "gradle", "apksigner"):
        require_tool(tool)
    if not KEYSTORE.is_file():
        raise SystemExit(f"ERROR: release keystore is missing: {KEYSTORE}")

    password = getpass.getpass("Keystore password (input hidden): ")
    if not password:
        raise SystemExit("ERROR: empty keystore password.")
    env = os.environ.copy()
    env["RA7IM_APK_KS_PASS"] = password

    run(["npm", "ci", "--no-audit", "--no-fund"], cwd=WEB_ROOT)
    run(["npm", "run", "build"], cwd=WEB_ROOT)
    if not WEB_DIST.is_dir():
        raise SystemExit("ERROR: React build did not produce ra7im-web/dist.")
    if WEB_ASSETS.exists():
        shutil.rmtree(WEB_ASSETS)
    shutil.copytree(WEB_DIST, WEB_ASSETS)

    ensure_model()
    run(["gradle", "--no-daemon", "assembleRelease"], env=env)
    env.pop("RA7IM_APK_KS_PASS", None)
    password = None
    verify_apk(APK)

    download_dir = Path("/storage/emulated/0/Download")
    if download_dir.is_dir():
        destination = download_dir / "RA7IM-Android.apk"
        shutil.copy2(APK, destination)
        print(f"Verified APK copied to: {destination}", flush=True)
    else:
        print(f"Verified APK: {APK}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
