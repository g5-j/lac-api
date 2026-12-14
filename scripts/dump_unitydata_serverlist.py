#!/usr/bin/env python3
import json, pathlib, re, subprocess, sys
tool = pathlib.Path(sys.argv[1])
root = pathlib.Path(".work/unity-assets")
out_root = pathlib.Path(".work/unitydata-dumps")
report_path = pathlib.Path("analysis/latest/unitydata-tool-serverlist.json")
out_root.mkdir(parents=True, exist_ok=True)
candidate = re.compile(r"(?:\.assets?$|\.bundle$|\.unity3d$|\.sharedassets[^/]*$|^globalgamemanagers$|^globalgame(?:managers|data)$|^level\d+$|\.resource$|\.ress$)", re.I)
needles = re.compile(r"getServerURL|createServerURL|deleteServerURL|ServerListAccess|ServerData\.php|lacrimesonline|https?://|server.?list|server.?browser", re.I)
files = [p for p in root.rglob("*") if p.is_file() and candidate.search(p.name)]
records, matches = [], []
for index, source in enumerate(files):
    rel = source.relative_to(root)
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", source.name)
    dest = out_root / f"{index:04d}_{safe}"
    dest.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run([str(tool), "dump", str(source), "-o", str(dest)], capture_output=True, text=True, timeout=180)
        records.append({"source": str(rel), "returncode": proc.returncode, "output_files": sum(1 for p in dest.rglob("*") if p.is_file()), "stderr_tail": proc.stderr[-1200:], "stdout_tail": proc.stdout[-1200:]})
    except subprocess.TimeoutExpired:
        records.append({"source": str(rel), "error": "timeout"})
    except Exception as exc:
        records.append({"source": str(rel), "error": str(exc)[:1000]})
    for dumped in dest.rglob("*"):
        if not dumped.is_file() or dumped.stat().st_size > 50000000:
            continue
        try:
            content = dumped.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line_no, line in enumerate(content.splitlines(), 1):
            if needles.search(line):
                matches.append({"source_asset": str(rel), "dump_file": str(dumped.relative_to(out_root)), "line": line_no, "text": line[:4000]})
report = {
    "tool": "Unity Technologies UnityDataTool v2.6.0",
    "input_root": str(root),
    "candidate_files": len(files),
    "successful_dumps": sum(1 for r in records if r.get("returncode") == 0),
    "dump_records": records,
    "match_count": len(matches),
    "matches": matches[:10000],
    "interpretation": "UnityDataTool native SerializedFile and AssetBundle dumps were searched for ServerListAccess fields and endpoint-like values. A text match is a candidate only; it must be tied to the correct MonoBehaviour instance."
}
report_path.parent.mkdir(parents=True, exist_ok=True)
report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
print(json.dumps({k:v for k,v in report.items() if k not in {"dump_records","matches"}}, indent=2))
for item in matches[:250]:
    print(json.dumps(item, ensure_ascii=False))
