import json
import pathlib
import re

ROOT = pathlib.Path(".work/assetripper-export/ExportedProject/Assets")
OUTPUT = pathlib.Path("analysis/latest/assetripper-serialized-components.json")
DOC_HEADER = re.compile(r"^--- !u!(\d+) &(-?\d+)", re.M)
GUID_RE = re.compile(r"(?m)^guid: ([0-9a-f]{32})$")
SCRIPT_RE = re.compile(r"m_Script:\s*\{fileID:\s*(-?\d+),\s*guid:\s*([0-9a-f]{32})")
GAME_OBJECT_RE = re.compile(r"m_GameObject:\s*\{fileID:\s*(-?\d+)")
TARGET_FIELDS = re.compile(r"^\s*(getServerURL|createServerURL|deleteServerURL|ips)\s*:", re.I)
PLACEHOLDER_GUIDS = {
    "0000000deadbeef15deadf00d0000000",
    "0000000000000000e000000000000000",
}

def parse_documents(data):
    headers = list(DOC_HEADER.finditer(data))
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(data)
        yield int(header.group(1)), header.group(2), data[header.end():end]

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
    server_objects = []
    target_components = []
    related_prefab_instances = []
    field_hits = []
    errors = []

    if ROOT.exists():
        for path in ROOT.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in {".unity", ".prefab", ".asset"}:
                continue
            try:
                data = path.read_text(encoding="utf-8", errors="replace")
                files_scanned += 1
                docs = list(parse_documents(data))
                docs_by_id = {file_id: (class_id, body) for class_id, file_id, body in docs}
                objects = {}

                for class_id, file_id, body in docs:
                    if class_id == 1:
                        name_match = re.search(r"(?m)^  m_Name: (.*)$", body)
                        name = name_match.group(1).strip() if name_match else ""
                        refs = re.findall(r"(?m)^  - component: \{fileID: (-?\d+)\}", body)
                        objects[file_id] = {"name": name, "components": refs, "body": body}
                        if name.casefold() == "serverlist":
                            component_docs = []
                            for ref in refs:
                                target = docs_by_id.get(ref)
                                if not target:
                                    component_docs.append({
                                        "file_id": ref,
                                        "document_found": False
                                    })
                                    continue
                                component_class, component_body = target
                                script = SCRIPT_RE.search(component_body)
                                game_object = GAME_OBJECT_RE.search(component_body)
                                guid = script.group(2) if script else None
                                fields = []
                                for line_no, line in enumerate(component_body.splitlines(), 1):
                                    if TARGET_FIELDS.search(line):
                                        fields.append({"line": line_no, "text": line.strip()})
                                        field_hits.append({
                                            "file": str(path.relative_to(ROOT)),
                                            "component_file_id": ref,
                                            "field": line.strip()
                                        })
                                entry = {
                                    "file_id": ref,
                                    "class_id": component_class,
                                    "document_found": True,
                                    "game_object_file_id": game_object.group(1) if game_object else None,
                                    "script_file_id": script.group(1) if script else None,
                                    "script_guid": guid,
                                    "script_asset": meta_by_guid.get(guid) if guid else None,
                                    "script_guid_is_placeholder": guid in PLACEHOLDER_GUIDS if guid else None,
                                    "target_fields": fields,
                                    "document": component_body[:24000]
                                }
                                component_docs.append(entry)
                                target_components.append({
                                    "scene_or_prefab": str(path.relative_to(ROOT)),
                                    "game_object_name": name,
                                    **entry
                                })
                            server_objects.append({
                                "file": str(path.relative_to(ROOT)),
                                "game_object_file_id": file_id,
                                "component_file_ids": refs,
                                "components": component_docs,
                                "document": body[:12000]
                            })

                for class_id, file_id, body in docs:
                    if class_id == 1001:
                        source_guid = re.search(r"m_SourcePrefab:.*guid:\s*([0-9a-f]{32})", body)
                        if source_guid:
                            related_prefab_instances.append({
                                "file": str(path.relative_to(ROOT)),
                                "prefab_instance_file_id": file_id,
                                "source_prefab_guid": source_guid.group(1),
                                "source_prefab_asset": meta_by_guid.get(source_guid.group(1)),
                                "document": body[:12000]
                            })
            except Exception as exc:
                errors.append({"file": str(path), "error": str(exc)[:500]})

    unresolved = [
        item for item in target_components
        if item.get("script_guid_is_placeholder") or not item.get("script_asset")
    ]
    report = {
        "method": "AssetRipper Unity YAML direct component-reference resolution",
        "assets_root_exists": ROOT.exists(),
        "files_scanned": files_scanned,
        "meta_guid_count": len(meta_by_guid),
        "serverlist_gameobjects": server_objects,
        "serverlist_component_documents": target_components,
        "related_prefab_instances": related_prefab_instances,
        "target_field_hits": field_hits,
        "unresolved_serverlist_components": unresolved,
        "errors": errors[:100],
        "interpretation": (
            "Each ServerList GameObject component reference is resolved within the same serialized file, "
            "including its Unity class ID, MonoBehaviour script GUID, and any serialized URL fields. "
            "Placeholder script GUIDs are explicitly marked unresolved and are not treated as class matches."
        )
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    summary = {
        "files_scanned": files_scanned,
        "meta_guid_count": len(meta_by_guid),
        "serverlist_gameobjects": len(server_objects),
        "serverlist_component_documents": len(target_components),
        "resolved_script_components": sum(1 for item in target_components if item.get("script_asset")),
        "target_field_hits": len(field_hits),
        "related_prefab_instances": len(related_prefab_instances),
        "errors": len(errors)
    }
    print(json.dumps(summary, indent=2))
    for item in target_components:
        print(json.dumps({
            "file": item["scene_or_prefab"],
            "game_object": item["game_object_name"],
            "component_file_id": item["file_id"],
            "class_id": item["class_id"],
            "script_guid": item["script_guid"],
            "script_asset": item["script_asset"],
            "target_fields": item["target_fields"]
        }, ensure_ascii=False))

if __name__ == "__main__":
    main()
