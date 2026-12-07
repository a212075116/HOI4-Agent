import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "test/tools"))
from symbol_scan_core import Image


def witness(image, table, slot):
    function = image.slot(table, slot)
    starts, ends, roots = image.functions()
    end = function
    for start, stop, root in zip(starts, ends, roots):
        if start < function:
            continue
        if start != end or root != function or stop - function > 512:
            break
        end = stop
    code = image.bytes(function, end - function) if end > function else b""
    if len(code) < 35 or code[:3] != b"\x48\x83\xec":
        raise ValueError("GETTER_PROLOGUE_UNRECOGNIZED")
    tail = code[-35:]
    if tail[:3] != b"\x48\x8b\x0d" or tail[7] != 0xb8 or tail[12] != 0xba or tail[17:19] != b"\x83\xb9" or tail[23:33] != bytes.fromhex("000f4fc24803c14883c4") or tail[33] != code[3] or tail[34] != 0xc3:
        raise ValueError("GETTER_RETURN_UNRECOGNIZED")
    primary, repeated = struct.unpack_from("<I", tail, 13)[0], struct.unpack_from("<I", tail, 19)[0]
    fallback = struct.unpack_from("<I", tail, 8)[0]
    if primary != repeated or not 0 < primary <= 65535 or not 0 < fallback <= 65535 or primary == fallback:
        raise ValueError("GETTER_FIELDS_INVALID")
    state = function + len(code) - 35 + 7 + struct.unpack_from("<i", tail, 3)[0]
    return {"function_rva": hex(function), "bytes": len(code), "sha256": hashlib.sha256(code).hexdigest(),
            "state_rva": hex(state), "primary": hex(primary), "fallback": hex(fallback), "return_bytes": tail.hex()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--symbols", type=Path)
    args = parser.parse_args()
    image = Image(args.image)
    catalog = (ROOT / "src/plugin/adapter/symbol_catalog.h").read_text(encoding="ascii")
    slot = int(re.search(r'NATIVE_SLOT\(NSY_OBS_COUNTRY,[^\n]+, 0, (\d+)\)', catalog)[1])
    tables = image.find_table(".?AVCInGameIdler@@", 0)
    if len(tables) != 1:
        raise SystemExit("INGAME_RTTI_AMBIGUOUS_OR_MISSING")
    proof = witness(image, tables[0], slot)
    matching = None
    if args.symbols:
        fields = dict(line.split("=", 1) for line in args.symbols.read_text(encoding="ascii").splitlines() if line)
        matching = fields["image_sha256"] == image.sha and all(int(fields[key], 0) == int(proof[value], 0) for key, value in (("core.gamestate", "state_rva"), ("field.var64.gamestate_primary", "primary"), ("field.var64.gamestate_fallback", "fallback")))
        if not matching:
            raise SystemExit("EXISTING_FIELD_WITNESS_MISMATCH")
    report = {"image_sha256": image.sha, "rtti": ".?AVCInGameIdler@@", "slot": slot, "table_rva": hex(tables[0]),
              "getter": proof, "existing_fields_match": matching, "runtime_approved": False,
              "scope": "Static PE/RTTI/unwind/getter evidence only; no game execution or real-world lifecycle proof"}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
