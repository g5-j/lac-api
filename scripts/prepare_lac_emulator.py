#!/usr/bin/env python3
import hashlib
import json
import pathlib
import re
import zipfile

SOURCE = pathlib.Path(".work/lac-latest.xapk")
ROOT = pathlib.Path(".work/emulator")
APK_DIR = ROOT / "apks"
OBB_DIR = ROOT / "obb"
PACKAGE = "com.MA.LAC"


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", pathlib.PurePosixPath(value).name)


def main() -> None:
    if not SOURCE.is_file():
        raise SystemExit(f"Missing XAPK: {SOURCE}")

    APK_DIR.mkdir(parents=True, exist_ok=True)
    OBB_DIR.mkdir(parents=True, exist_ok=True)
    apk_entries = []
    obb_entries = []
    manifest_data = {}

    with zipfile.ZipFile(SOURCE) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = info.filename.lower()
            if pathlib.PurePosixPath(name).name == "manifest.json":
                try:
                    manifest_data = json.loads(archive.read(info))
                except Exception:
                    manifest_data = {}
            if name.endswith(".apk"):
                payload = archive.read(info)
                output = APK_DIR / f"{len(apk_entries):02d}_{safe_name(info.filename)}"
                output.write_bytes(payload)
                abis = set()
                with zipfile.ZipFile(output) as apk:
                    for member in apk.namelist():
                        match = re.match(r"lib/([^/]+)/", member)
                        if match:
                            abis.add(match.group(1))
                apk_entries.append({
                    "archive_path": info.filename,
                    "file": str(output),
                    "size": len(payload),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "native_abis": sorted(abis),
                })
            elif name.endswith(".obb"):
                payload = archive.read(info)
                output = OBB_DIR / safe_name(info.filename)
                output.write_bytes(payload)
                obb_entries.append({
                    "archive_path": info.filename,
                    "file": str(output),
                    "size": len(payload),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                })

    if not apk_entries:
        raise SystemExit("The XAPK contains no APK files.")

    report = {
        "package_expected": PACKAGE,
        "source": str(SOURCE),
        "xapk_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "manifest": manifest_data,
        "apk_count": len(apk_entries),
        "apks": apk_entries,
        "obb_count": len(obb_entries),
        "obb": obb_entries,
        "note": "Read-only package preparation. No protection bypass or game-state modification.",
    }
    (ROOT / "package-layout.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "apk_count": len(apk_entries),
        "obb_count": len(obb_entries),
        "native_abis": sorted({abi for item in apk_entries for abi in item["native_abis"]}),
        "xapk_sha256": report["xapk_sha256"],
    }, indent=2))


if __name__ == "__main__":
    main()
