#!/usr/bin/env python3
import json
import pathlib
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit, urlunsplit

ROOT = pathlib.Path(".work/emulator")
PACKAGE = "com.MA.LAC"
REPORT = {
    "package": PACKAGE,
    "emulator_api": 35,
    "emulator_abi": None,
    "install_attempted": False,
    "install_succeeded": False,
    "launch_attempted": False,
    "launch_succeeded": False,
    "navigation_actions": [],
    "refresh_clicked": False,
    "visible_ui_text": [],
    "observed_url_candidates": [],
    "limitations": [
        "This is an experimental x86_64 Android emulator run, not a physical-device reproduction.",
        "A URL appearing in logs is only a candidate until correlated with the server-list refresh and returned list data.",
        "HTTPS payloads are not decrypted and app security controls are not bypassed.",
        "Only normal public server-browser navigation is attempted; no create/delete/share actions are invoked.",
    ],
}


def run(args, timeout=60, check=False):
    result = subprocess.run(
        args, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=timeout
    )
    if check and result.returncode:
        raise RuntimeError(result.stdout[-4000:])
    return result.returncode, result.stdout


def adb(*args, timeout=60, check=False):
    return run(["adb", *args], timeout=timeout, check=check)


def save_text(name, content):
    (ROOT / name).write_text(content, encoding="utf-8", errors="replace")


def dump_ui(name):
    adb("shell", "uiautomator", "dump", "/sdcard/lac-window.xml", timeout=40)
    code, xml_text = adb("shell", "cat", "/sdcard/lac-window.xml", timeout=20)
    save_text(name, xml_text)
    if code:
        return None
    try:
        return ET.fromstring(xml_text)
    except ET.ParseError:
        return None


def node_label(node):
    return " ".join(x for x in (
        node.attrib.get("text", "").strip(),
        node.attrib.get("content-desc", "").strip()
    ) if x)


def find_click_target(root, labels):
    if root is None:
        return None
    parents = {child: parent for parent in root.iter() for child in parent}
    for node in root.iter():
        label = node_label(node).lower()
        if not label:
            continue
        if not any(term in label for term in labels):
            continue
        current = node
        while current is not None:
            if current.attrib.get("clickable", "false").lower() == "true":
                bounds = current.attrib.get("bounds", "")
                match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds)
                if match:
                    x1, y1, x2, y2 = map(int, match.groups())
                    return (label, (x1 + x2) // 2, (y1 + y2) // 2)
            current = parents.get(current)
    return None


def visible_text(root):
    if root is None:
        return []
    values = []
    for node in root.iter():
        value = node_label(node)
        if value and value not in values:
            values.append(value[:160])
    return values[:160]


def click_matching(labels, description):
    root = dump_ui("ui-before-" + re.sub(r"[^a-z0-9]+", "-", description.lower()).strip("-") + ".xml")
    target = find_click_target(root, labels)
    if not target:
        REPORT["navigation_actions"].append({
            "target": description, "clicked": False, "reason": "No matching clickable UI label"
        })
        return False
    label, x, y = target
    code, output = adb("shell", "input", "tap", str(x), str(y), timeout=15)
    REPORT["navigation_actions"].append({
        "target": description, "matched_label": label,
        "coordinates": [x, y], "clicked": code == 0
    })
    time.sleep(8)
    return code == 0


def sanitize_line(line):
    line = re.sub(
        r"(?i)(authorization|cookie|set-cookie|password|passwd|token|secret|api[_-]?key)"
        r"(\s*[:=]\s*)([^\s,;]+)",
        r"\1\2[REDACTED]", line
    )
    line = re.sub(
        r"(?i)(https?://[^\s\"'<>?]+)\?[^\s\"'<>]*",
        r"\1?[QUERY_REDACTED]", line
    )
    return line


def extract_urls(lines):
    found = []
    pattern = re.compile(r"https?://[^\s\"'<>]+", re.I)
    for line in lines:
        for raw in pattern.findall(line):
            raw = raw.rstrip("),;]")
            try:
                parts = urlsplit(raw)
                if not parts.scheme or not parts.netloc:
                    continue
                safe = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
                if safe not in found:
                    found.append(safe)
            except Exception:
                pass
    return found[:100]


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    code, abi = adb("shell", "getprop", "ro.product.cpu.abilist")
    REPORT["emulator_abi"] = abi.strip()
    apk_files = sorted(str(path) for path in (ROOT / "apks").glob("*.apk"))
    if not apk_files:
        raise SystemExit("No extracted APKs were found.")

    REPORT["install_attempted"] = True
    install_code, install_output = adb(
        "install-multiple", "-r", *apk_files, timeout=300
    )
    save_text("install.log", install_output)
    REPORT["install_succeeded"] = install_code == 0 and "Success" in install_output
    REPORT["install_output_tail"] = install_output[-3000:]

    if not REPORT["install_succeeded"]:
        REPORT["result"] = "install_failed"
        REPORT["likely_abi_issue"] = any(
            term in install_output.lower()
            for term in ("no matching abis", "native libraries", "abi")
        )
    else:
        for obb in sorted((ROOT / "obb").glob("*")):
            if obb.is_file():
                adb("shell", "mkdir", "-p", f"/sdcard/Android/obb/{PACKAGE}")
                code, output = adb("push", str(obb), f"/sdcard/Android/obb/{PACKAGE}/{obb.name}", timeout=180)
                REPORT.setdefault("obb_push", []).append({
                    "file": obb.name, "success": code == 0, "output": output[-500:]
                })

        adb("logcat", "-c", timeout=20)
        REPORT["launch_attempted"] = True
        launch_code, launch_output = adb(
            "shell", "monkey", "-p", PACKAGE, "1", timeout=45
        )
        REPORT["launch_output"] = launch_output[-2000:]
        time.sleep(90)
        code, activity = adb("shell", "dumpsys", "activity", "activities", timeout=30)
        save_text("activities.txt", activity[-30000:])
        REPORT["launch_succeeded"] = (
            "Events injected: 1" in launch_output
            and PACKAGE in activity
        )

        root = dump_ui("ui-initial.xml")
        REPORT["visible_ui_text"] = visible_text(root)

        # Navigate only through visible, text-labelled public multiplayer/server controls.
        nav_labels = [
            (["multiplayer", "server browser", "online"], "multiplayer menu"),
            (["public servers", "internet servers", "server list", "servers"], "public server list"),
        ]
        for labels, description in nav_labels:
            if click_matching(labels, description):
                root = dump_ui("ui-after-" + re.sub(r"[^a-z0-9]+", "-", description.lower()).strip("-") + ".xml")
                REPORT["visible_ui_text"] = visible_text(root)

        refresh_labels = ["refresh", "reload", "refresh list", "update servers"]
        root = dump_ui("ui-before-refresh.xml")
        refresh_target = find_click_target(root, refresh_labels)
        if refresh_target:
            label, x, y = refresh_target
            code, output = adb("shell", "input", "tap", str(x), str(y), timeout=15)
            REPORT["refresh_clicked"] = code == 0
            REPORT["refresh_label"] = label
            time.sleep(20)
        else:
            REPORT["refresh_reason"] = "No visible, text-labelled refresh control was exposed to UIAutomator."

        root = dump_ui("ui-final.xml")
        REPORT["visible_ui_text"] = visible_text(root)
        code, screenshot = adb("exec-out", "screencap", "-p", timeout=30)
        if code == 0:
            (ROOT / "screen-final.png").write_bytes(
                subprocess.run(
                    ["adb", "exec-out", "screencap", "-p"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30
                ).stdout
            )

        log_code, logcat = adb("logcat", "-d", "-t", "12000", timeout=60)
        selected = [
            sanitize_line(line) for line in logcat.splitlines()
            if re.search(
                r"ServerList|GetServers|Unity|UnityWebRequest|\bWWW\b|"
                r"Http|OkHttp|SSL|Connectivity|network|lacrimes|server",
                line, re.I
            )
        ]
        save_text("logcat-filtered.txt", "\n".join(selected[-5000:]) + "\n")
        REPORT["observed_url_candidates"] = extract_urls(selected)
        REPORT["result"] = (
            "refresh_clicked" if REPORT["refresh_clicked"]
            else "launched_without_confirmed_refresh"
        )

    (ROOT / "experiment-report.json").write_text(
        json.dumps(REPORT, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(REPORT, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
