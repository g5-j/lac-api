import json
import pathlib
import re

EXPORT_ROOT = pathlib.Path(".work/assetripper-export")
OUTPUT = pathlib.Path("analysis/latest/assetripper-serialized-components.json")
DOC_HEADER = re.compile(r"^--- !u!(\\d+) &(-?\\d+)", re.M)
GUID_RE = re.compile(r"(?m)^guid: ([0-9a-f]{32})$")
SCRIPT_RE = re.compile(r"m_Script:\\s*\\{fileID:\\s*(-?\\d+),\\s*guid:\\s*([0-9a-f]{32})")
GAME_OBJECT_RE = re.compile(r"m_GameObject:\\s*\\{fileID:\\s*(-?\\d+)")
TARGET_FIELDS = re.compile(r"^\\s*(getServerURL|createServerURL|deleteServerURL|ips)\\s*:", re.I)
SERVER_CONTEXT = re.compile(r"server|browser|multiplayer|online|network|internet|public", re.I)
URL_RE = re.compile(r"https?://|\\.php(?:[?\\s]|$)", re.I)
TEXT_ASSET_EXTENSIONS = {".txt", ".json", ".xml", ".csv", ".ini", ".cfg", ".config", ".yaml", ".yml"}
TEXT_ASSET_CONTEXT = re.compile(
    r"server.?list|server.?browser|server.?data|server.?url|"
    r"getServerURL|createServerURL|deleteServerURL|lacrimesonline|https?://",
    re.I
)
PLACEHOLDER_GUIDS = {
    "0000000deadbeef15deadf00d0000000",
    "0000000000000000e000000000000000",
}

def locate_assets_root():
    if not EXPORT_ROOT.exists():
        return None
    candidates = [p for p in EXPORT_ROOT.rglob("Assets") if p.is_dir()]
    candidates.sort(key=lambda p: (len(p.parts), str(p)))
    return candidates[0] if candidates else EXPORT_ROOT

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
    root = locate_assets_root()
    meta_by_guid = {}
    if root and root.exists():
        for meta in root.rglob("*.meta"):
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
    prefab_modification_hits = []
    field_hits = []
    serialized_url_hits = []
    text_asset_hits = []
    errors = []

    if root and root.exists():
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            relative = str(path.relative_to(root))
            suffix = path.suffix.lower()

            if suffix in TEXT_ASSET_EXTENSIONS and path.stat().st_size <= 2_000_000:
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                    if TEXT_ASSET_CONTEXT.search(text) or SERVER_CONTEXT.search(path.stem):
                        text_asset_hits.append({
                            "file": relative,
                            "size": path.stat().st_size,
                            "matching_lines": lines_matching(text, TEXT_ASSET_CONTEXT)[:100],
                            "content": text[:30000]
                        })
                except Exception as exc:
                    errors.append({"file": relative, "error": str(exc)[:500]})

            if suffix not in {".unity", ".prefab", ".asset"}:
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
                        refs = re.findall(r"(?m)^  - component: \\{fileID: (-?\\d+)\\}", body)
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
                                        "file": relative,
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
                                    "scene_or_prefab": relative,
                                    "game_object_name": name,
                                    **entry
                                })
                            server_objects.append({
                                "file": relative,
                                "game_object_file_id": file_id,
                                "component_file_ids": refs,
                                "components": component_docs,
                                "document": body[:12000]
                            })

                for class_id, file_id, body in docs:
                    if class_id == 114:
                        script = SCRIPT_RE.search(body)
                        game_object = GAME_OBJECT_RE.search(body)
                        go_id = game_object.group(1) if game_object else None
                        go = objects.get(go_id, {})
                        go_name = go.get("name", "")
                        guid = script.group(2) if script else None
                        fields = lines_matching(body, TARGET_FIELDS)
                        context_hits = lines_matching(body, SERVER_CONTEXT)
                        url_lines = lines_matching(body, URL_RE)
                        if fields or context_hits or url_lines or SERVER_CONTEXT.search(go_name):
                            all_relevant_components.append({
                                "file": relative,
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
                            })
                            for field in fields:
                                field_hits.append({
                                    "file": relative,
                                    "game_object_name": go_name,
                                    "component_file_id": file_id,
                                    "field": field["text"]
                                })
                        for line_no, line in enumerate(body.splitlines(), 1):
                            if URL_RE.search(line):
                                serialized_url_hits.append({
                                    "file": relative,
                                    "component_file_id": file_id,
                                    "game_object_name": go_name,
                                    "line": line_no,
                                    "text": line.strip()[:1000]
                                })

                    if class_id == 1001:
                        source_guid = re.search(r"m_SourcePrefab:.*guid:\\s*([0-9a-f]{32})", body)
                        modifications = []
                        for match in re.finditer(
                            r"(?ms)^    - target:.*?^      propertyPath: (.*?)\\n      value: (.*?)\\n      objectReference: (.*?)(?=^    - target:|^  m_RemovedComponents:|\\Z)",
                            body
                        ):
                            prop, value, object_ref = [part.strip() for part in match.groups()]
                            if TARGET_FIELDS.search(prop) or URL_RE.search(value):
                                record = {
                                    "file": relative,
                                    "prefab_instance_file_id": file_id,
                                    "property_path": prop,
                                    "value": value[:2000],
                                    "object_reference": object_ref[:500]
                                }
                                modifications.append(record)
                                prefab_modification_hits.append(record)
                        if source_guid or modifications:
                            related_prefab_instances.append({
                                "file": relative,
                                "prefab_instance_file_id": file_id,
                                "source_prefab_guid": source_guid.group(1) if source_guid else None,
                                "source_prefab_asset": meta_by_guid.get(source_guid.group(1)) if source_guid else None,
                                "modification_hits": modifications,
                                "document": body[:16000]
                            })
            except Exception as exc:
                errors.append({"file": relative, "error": str(exc)[:500]})

    unresolved = [
        item for item in target_components
        if item.get("script_guid_is_placeholder") or not item.get("script_asset")
    ]
    report = {
        "method": "AssetRipper Unity YAML, prefab modification, TextAsset, and MonoBehaviour scan",
        "assets_root_exists": bool(root and root.exists()),
        "assets_root": str(root) if root else None,
        "export_root_exists": EXPORT_ROOT.exists(),
        "files_scanned": files_scanned,
        "meta_guid_count": len(meta_by_guid),
        "serverlist_gameobjects": server_objects,
        "serverlist_component_documents": target_components,
        "all_server_relevant_monobehaviours": all_relevant_components,
        "serialized_url_hits": serialized_url_hits,
        "related_prefab_instances": related_prefab_instances,
        "prefab_modification_hits": prefab_modification_hits,
        "text_asset_hits": text_asset_hits,
        "target_field_hits": field_hits,
        "unresolved_serverlist_components": unresolved,
        "errors": errors[:100],
        "interpretation": (
            "The scan resolves components on exact ServerList GameObjects, scans every MonoBehaviour, "
            "captures relevant PrefabInstance property modifications, and preserves matching text assets. "
            "Placeholder script GUIDs are not treated as class matches."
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
        "prefab_modification_hits": len(prefab_modification_hits),
        "text_asset_hits": len(text_asset_hits),
        "target_field_hits": len(field_hits),
        "related_prefab_instances": len(related_prefab_instances),
        "errors": len(errors)
    }
    print(json.dumps(summary, indent=2))
    for item in text_asset_hits:
        print(json.dumps({"text_asset": item["file"], "matching_lines": item["matching_lines"], "content": item["content"][:6000]}, ensure_ascii=False))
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
