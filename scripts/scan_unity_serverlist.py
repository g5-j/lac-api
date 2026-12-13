import json
import pathlib
import re

ROOT = pathlib.Path(".work/assetripper-export/ExportedProject/Assets")
OUTPUT = pathlib.Path("analysis/latest/assetripper-serialized-components.json")
DOC_HEADER = re.compile(r"^--- !u!(\d+) &(-?\d+)", re.M)
GUID_RE = re.compile(r"(?m)^guid: ([0-9a-f]{32})$")
TARGET_FIELDS = re.compile(r"^\s*(getServerURL|createServerURL|deleteServerURL|ips)\s*:")

def main():
    meta_by_guid = {}
    if ROOT.exists():
        for meta in ROOT.rglob("*.meta"):
            try:
                match = GUID_RE.search(meta.read_text(encoding="utf-8", errors="replace"))
                if match:
                    meta_by_guid[match.group(1)] = str(meta.with_suffix(""))
            except OSError:
                pass

    files_scanned = 0
    components = []
    server_objects = []
    errors = []

    if ROOT.exists():
        for path in ROOT.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in {".unity", ".prefab", ".asset"}:
                continue
            try:
                data = path.read_text(encoding="utf-8", errors="replace")
                files_scanned += 1
                headers = list(DOC_HEADER.finditer(data))
                docs = []
                for index, header in enumerate(headers):
                    end = headers[index + 1].start() if index + 1 < len(headers) else len(data)
                    docs.append((int(header.group(1)), header.group(2), data[header.end():end]))

                game_object_refs = {}
                for class_id, file_id, body in docs:
                    if class_id != 1:
                        continue
                    name_match = re.search(r"(?m)^  m_Name: (.*)$", body)
                    name = name_match.group(1).strip() if name_match else ""
                    refs = re.findall(r"(?m)^  - component: \{fileID: (-?\d+)\}", body)
                    for ref in refs:
                        game_object_refs[ref] = {
                            "game_object_file_id": file_id,
                            "game_object_name": name
                        }
                    if name.lower() == "serverlist":
                        server_objects.append({
                            "file": str(path.relative_to(ROOT)),
                            "game_object_file_id": file_id,
                            "component_file_ids": refs,
                            "document": body[:12000]
                        })

                for class_id, file_id, body in docs:
                    if class_id != 114:
                        continue
                    field_lines = []
                    for line_no, line in enumerate(body.splitlines(), 1):
                        if TARGET_FIELDS.search(line):
                            field_lines.append({
                                "line_in_document": line_no,
                                "text": line.strip()
                            })
                    script_match = re.search(
                        r"m_Script: \{fileID: -?\d+, guid: ([0-9a-f]{32})",
                        body
                    )
                    if not field_lines and file_id not in game_object_refs:
                        continue
                    guid = script_match.group(1) if script_match else None
                    components.append({
                        "file": str(path.relative_to(ROOT)),
                        "component_file_id": file_id,
                        "game_object": game_object_refs.get(file_id),
                        "script_guid": guid,
                        "script_asset": meta_by_guid.get(guid) if guid else None,
                        "target_fields": field_lines,
                        "document": body[:16000]
                    })
            except Exception as exc:
                errors.append({"file": str(path), "error": str(exc)[:500]})

    report = {
        "method": "AssetRipper Unity YAML serialized component and GameObject reference scan",
        "assets_root_exists": ROOT.exists(),
        "files_scanned": files_scanned,
        "serverlist_gameobjects": server_objects,
        "candidate_monobehaviours": components,
        "errors": errors[:100],
        "interpretation": (
            "A matching component document and its script GUID identify serialized "
            "field ownership. Endpoint values are reported only when explicitly "
            "present in the exported YAML."
        )
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        "files_scanned": files_scanned,
        "serverlist_gameobjects": len(server_objects),
        "candidate_monobehaviours": len(components),
        "errors": len(errors)
    }, indent=2))
    for item in components:
        print(json.dumps({
            "file": item["file"],
            "component_file_id": item["component_file_id"],
            "game_object": item["game_object"],
            "script_guid": item["script_guid"],
            "script_asset": item["script_asset"],
            "target_fields": item["target_fields"]
        }, ensure_ascii=False))

if __name__ == "__main__":
    main()
