import json
import pathlib
import re

EXPORT_ROOT = pathlib.Path(".work/assetripper-export")
ROOT = None

def locate_assets_root():
    if not EXPORT_ROOT.exists():
        return None
    candidates = [p for p in EXPORT_ROOT.rglob("Assets") if p.is_dir()]
    candidates.sort(key=lambda p: (len(p.parts), str(p)))
    if candidates:
        return candidates[0]
    return EXPORT_ROOT
OUTPUT = pathlib.Path("analysis/latest/assetripper-serialized-components.json")
DOC_HEADER = re.compile(r"^--- !u!(\d+) &(-?\d+)", re.M)
GUID_RE = re.compile(r"(?m)^guid: ([0-9a-f]{32})$")
SCRIPT_RE = re.compile(r"m_Script:\s*\{fileID:\s*(-?\d+),\s*guid:\s*([0-9a-f]{32})")
GAME_OBJECT_RE = re.compile(r"m_GameObject:\s*\{fileID:\s*(-?\d+)")
TARGET_FIELDS = re.compile(r"^\s*(getServerURL|createServerURL|deleteServerURL|ips)\s*:", re.I)
SERVER_CONTEXT = re.compile(r"server|browser|multiplayer|online|network|internet|public", re.I)
PLACEHOLDER_GUIDS = {
    "0000000deadbeef15deadf00d0000000",
    "0000000000000000e000000000000000",
}

def parse_documents(data):
    headers = list(DOC_HEADER.finditer(data))
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(data)
        yield int(header.group(1)), header.group(2), data[header.end():end]

def lines_matching(body, pattern):
    return [
        {"line": line_no, "text": line.strip()}
        for line_no, line in enumerate(body.splitlines(), 1)
        if pattern.search(line)
    ]

def main():
    global ROOT
    ROOT = locate_assets_root()
    meta_by_guid = {}
    if ROOT and ROOT.exists():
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
    all_relevant_components = []
    related_prefab_instances = []
    field_hits = []
    serialized_url_hits = []
    errors = []

    if ROOT and ROOT.exists():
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

                for class_id, file_id, body in docs:
                    if class_id == 1:
                        obj = objects.get(file_id, {})
                        name = obj.get("name", "")
                        refs = obj.get("components", [])
                        if name.casefold() == "serverlist":
                            component_docs = []
                            for ref in refs:
                                target = docs_by_id.get(ref)
                                if not target:
                                    component_docs.append({"file_id": ref, "document_found": False})
                                    continue
                                component_class, component_body = target
                                script = SCRIPT_RE.search(component_body)
                                game_object = GAME_OBJECT_RE.search(component_body)
                                guid = script.group(2) if script else None
                                fields = lines_matching(component_body, TARGET_FIELDS)
                                for field in fields:
                                    field_hits.append({
                                        "file": str(path.relative_to(ROOT)),
                                        "game_object_name": name,
                                        "component_file_id": ref,
                                        "field": field["text"]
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

                # Scan every MonoBehaviour, not only components attached directly to
                # a GameObject named ServerList. IL2CPP projects may serialize the
                # browser component on a differently named object or prefab.
                for class_id, file_id, body in docs:
                    if class_id != 114:
                        continue
                    script = SCRIPT_RE.search(body)
                    game_object = GAME_OBJECT_RE.search(body)
                    go_id = game_object.group(1) if game_object else None
                    go = objects.get(go_id, {})
                    go_name = go.get("name", "")
                    guid = script.group(2) if script else None
                    fields = lines_matching(body, TARGET_FIELDS)
                    context_hits = lines_matching(body, SERVER_CONTEXT)
                    url_lines = lines_matching(body, re.compile(r"https?://|\.php(?:[?\s]|$)", re.I))
                    if fields or context_hits or url_lines or SERVER_CONTEXT.search(go_name):
                        item = {
                            "file": str(path.relative_to(ROOT)),
                            "component_file_id": file_id,
                            "game_object_file_id": go_id,
                            "game_object_name": go_name,
                            "script_file_id": script.group(1) if script else None,
                            "script_guid": guid,
                            "script_asset": meta_by_guid.get(guid) if guid else None,
                            "script_guid_is_placeholder": guid in PLACEHOLDER_GUIDS if guid else None,
                            "target_fields": fields,
                            "server_context_lines": context_hits[:40],
                            "url_lines": url_lines[:40],
                            "document": body[:16000]
                        }
                        all_relevant_components.append(item)
                        for field in fields:
                            field_hits.append({
                                "file": str(path.relative_to(ROOT)),
                                "game_object_name": go_name,
                                "component_file_id": file_id,
                                "field": field["text"]
                            })
                    for line_no, line in enumerate(body.splitlines(), 1):
                        if re.search(r"https?://|\.php(?:[?\s]|$)", line, re.I):
                            serialized_url_hits.append({
                                "file": str(path.relative_to(ROOT)),
                                "component_file_id": file_id,
                                "game_object_name": go_name,
                                "line": line_no,
                                "text": line.strip()[:1000]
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
        "method": "AssetRipper Unity YAML full MonoBehaviour and prefab modification scan",
        "assets_root_exists": bool(ROOT and ROOT.exists()),
        "assets_root": str(ROOT) if ROOT else None,
        "export_root_exists": EXPORT_ROOT.exists(),
        "files_scanned": files_scanned,
        "meta_guid_count": len(meta_by_guid),
        "serverlist_gameobjects": server_objects,
        "serverlist_component_documents": target_components,
        "all_server_relevant_monobehaviours": all_relevant_components,
        "serialized_url_hits": serialized_url_hits,
        "related_prefab_instances": related_prefab_instances,
        "target_field_hits": field_hits,
        "unresolved_serverlist_components": unresolved,
        "errors": errors[:100],
        "interpretation": (
            "The scan resolves components on exact ServerList GameObjects and independently scans every "
            "MonoBehaviour in every exported scene, prefab, and asset for server-browser field names, "
            "server-related serialized context, and URL values. Placeholder script GUIDs are not treated "
            "as class matches."
        )
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    summary = {
        "files_scanned": files_scanned,
        "meta_guid_count": len(meta_by_guid),
        "serverlist_gameobjects": len(server_objects),
        "serverlist_component_documents": len(target_components),
        "all_server_relevant_monobehaviours": len(all_relevant_components),
        "serialized_url_hits": len(serialized_url_hits),
        "target_field_hits": len(field_hits),
        "related_prefab_instances": len(related_prefab_instances),
        "errors": len(errors)
    }
    print(json.dumps(summary, indent=2))
    for item in all_relevant_components[:300]:
        print(json.dumps({
            "file": item["file"],
            "game_object": item["game_object_name"],
            "component_file_id": item["component_file_id"],
            "script_guid": item["script_guid"],
            "target_fields": item["target_fields"],
            "url_lines": item["url_lines"]
        }, ensure_ascii=False))

if __name__ == "__main__":
    main()
