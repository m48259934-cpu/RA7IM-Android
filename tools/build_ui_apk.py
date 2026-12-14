#!/usr/bin/env python3
from pathlib import Path
from zipfile import ZipFile, ZIP_STORED
from copy import copy
import shutil
import subprocess
import os
import getpass

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "app/build/RA7IM-FilePicker.apk"
HTML = ROOT / "app/src/main/assets/index.html"
KEY = ROOT / "tools/ra7im-test.keystore"
BUILD = ROOT / "app/build"

UNSIGNED = BUILD / "RA7IM-AI-ChatGPT-UI-unsigned.apk"
ALIGNED = BUILD / "RA7IM-AI-ChatGPT-UI-aligned.apk"
SIGNED = BUILD / "RA7IM-AI-ChatGPT-UI.apk"
TARGET = "assets/index.html"

def require_tool(name):
    if not shutil.which(name):
        raise SystemExit(f"ERROR: {name} is not installed in Termux.")

for path in (BASE, HTML, KEY):
    if not path.exists():
        raise SystemExit(f"ERROR: required file is missing: {path}")

require_tool("zipalign")
require_tool("apksigner")
BUILD.mkdir(parents=True, exist_ok=True)

with ZipFile(BASE, "r") as src:
    if TARGET not in src.namelist():
        raise SystemExit(f"ERROR: {TARGET} is missing from the base APK.")

    with ZipFile(UNSIGNED, "w") as dst:
        for info in src.infolist():
            name = info.filename
            upper = name.upper()

            if upper.startswith("META-INF/") and upper.endswith(
                (".SF", ".RSA", ".DSA", ".EC", ".MF")
            ):
                continue

            data = HTML.read_bytes() if name == TARGET else src.read(name)
            entry = copy(info)

            if name == "resources.arsc":
                entry.compress_type = ZIP_STORED

            dst.writestr(entry, data)

print("Aligning APK...", flush=True)
subprocess.run(
    ["zipalign", "-f", "4", str(UNSIGNED), str(ALIGNED)],
    check=True
)

password = getpass.getpass("Keystore password (input hidden): ")
if not password:
    raise SystemExit("ERROR: Empty password.")

env = os.environ.copy()
env["RA7IM_APK_KS_PASS"] = password

print("Signing APK...", flush=True)

try:
    subprocess.run([
        "apksigner", "sign",
        "--ks", str(KEY),
        "--ks-key-alias", "ra7im",
        "--ks-pass", "env:RA7IM_APK_KS_PASS",
        "--out", str(SIGNED),
        str(ALIGNED)
    ], check=True, env=env)
finally:
    env.pop("RA7IM_APK_KS_PASS", None)
    password = None

print("Verifying APK signature...", flush=True)
subprocess.run(
    ["apksigner", "verify", "--verbose", str(SIGNED)],
    check=True
)

download_dir = Path("/storage/emulated/0/Download")
if download_dir.is_dir():
    destination = download_dir / SIGNED.name
    shutil.copy2(SIGNED, destination)
    print(f"\nAPK verified and copied to: {destination}")
else:
    print(f"\nAPK verified: {SIGNED}")
    print("Shared Download folder is unavailable; copy the APK manually.")
