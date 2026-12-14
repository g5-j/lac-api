#!/usr/bin/env python3
import json, pathlib, re
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from elftools.elf.elffile import ELFFile

binary = pathlib.Path(".work/extracted/libil2cpp.so")
dump = pathlib.Path(".work/dumper-output/dump.cs")
out_json = pathlib.Path("analysis/latest/server-method-disassembly.json")
out_text = pathlib.Path("analysis/latest/server-method-disassembly.txt")
class_re = re.compile(r"^\s*(?:(?:public|private|protected|internal|abstract|sealed|static|partial)\s+)*class\s+([\w<>]+)")
rva_re = re.compile(r"RVA:\s*0x([0-9a-fA-F]+).*?Offset:\s*0x([0-9a-fA-F]+)(?:.*?VA:\s*0x([0-9a-fA-F]+))?")
method_re = re.compile(r"\b([A-Za-z_][\w<>.]*)\s*\(")
target_classes = ("ServerListAccess", "GetServers", "SetServers")
target_methods = {"GetServerList", "GetServers", "GetPublicIP", "SetServers", "ShareServer", "ConnectRandomIP", "MoveNext"}
if not binary.is_file() or not dump.is_file():
    raise SystemExit("Required libil2cpp.so or dump.cs is missing.")

targets, current_class, pending = [], "", None
for line_no, line in enumerate(dump.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
    cm = class_re.search(line)
    if cm:
        current_class = cm.group(1)
    rm = rva_re.search(line)
    if rm:
        pending = {"class": current_class, "rva": int(rm.group(1),16), "file_offset": int(rm.group(2),16), "va": int(rm.group(3),16) if rm.group(3) else None, "source_line": line_no}
        continue
    if pending and "(" in line:
        mm = method_re.search(line)
        name = mm.group(1).split(".")[-1] if mm else ""
        pending["method"], pending["declaration"] = name, line.strip()[:500]
        if any(token.lower() in pending["class"].lower() for token in target_classes) or name in target_methods:
            targets.append(pending)
        pending = None

records = []
text_lines = ["# ARM64 disassembly excerpts for LAC server-browser methods", "", "Il2CppDumper file offsets are checked against ELF PT_LOAD bounds.", "Instruction-level evidence only; this is not reconstructed C# source.", ""]
with binary.open("rb") as stream:
    elf = ELFFile(stream)
    if elf["e_machine"] != "EM_AARCH64":
        raise SystemExit("Expected AArch64 ELF, got " + str(elf["e_machine"]))
    segments = [(s["p_offset"],s["p_filesz"],s["p_vaddr"],s["p_memsz"]) for s in elf.iter_segments() if s["p_type"] == "PT_LOAD"]
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    seen = set()
    for item in targets:
        key = (item["class"],item["method"],item["file_offset"])
        if key in seen:
            continue
        seen.add(key)
        offset = item["file_offset"]
        segment = next((s for s in segments if s[0] <= offset < s[0]+s[1]),None)
        if not segment:
            records.append({**item,"error":"file offset is outside every PT_LOAD file range"})
            continue
        stream.seek(offset)
        code = stream.read(min(4096,segment[0]+segment[1]-offset))
        instructions = []
        for ins in md.disasm(code,item["va"] if item["va"] is not None else item["rva"]):
            instructions.append({"address":hex(ins.address),"mnemonic":ins.mnemonic,"operands":ins.op_str})
            if ins.mnemonic in {"ret","brk"} and len(instructions) >= 4:
                break
            if len(instructions) >= 180:
                break
        records.append({**item,"bytes_read":len(code),"instruction_count":len(instructions),"instructions":instructions})
        text_lines.extend([f"## {item['class']}::{item['method']} (RVA {hex(item['rva'])}, file offset {hex(offset)})",item.get("declaration",""),""])
        text_lines.extend(f"{i['address']}: {i['mnemonic']} {i['operands']}".rstrip() for i in instructions)
        text_lines.append("")
report = {"binary":str(binary),"architecture":"AArch64","target_methods_found":len(targets),"disassembled_methods":sum(1 for r in records if r.get("instructions")),"methods":records,"note":"Offsets are read from Il2CppDumper RVA/Offset/VA comments; file offsets are validated against ELF PT_LOAD segments before reading."}
out_json.parent.mkdir(parents=True,exist_ok=True)
out_json.write_text(json.dumps(report,indent=2),encoding="utf-8")
out_text.write_text("\n".join(text_lines)+"\n",encoding="utf-8")
print(json.dumps({k:v for k,v in report.items() if k!="methods"},indent=2))
