"""Validate `protocol/operations.json` and generate ASCII C header `src/plugin/agent_bridge/opcodes_gen.h`.

Run `python tools/gen_protocol.py` after editing `protocol/operations.json`.
Run `python tools/gen_protocol.py --check` in CI / `verify_all.py` to enforce zero C<->Python drift.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "protocol" / "operations.json"
OUT_HEADER = ROOT / "src" / "plugin" / "agent_bridge" / "opcodes_gen.h"


ALLOWED_ROW_KEYS = frozenset({
    "opcode",
    "c_macro",
    "name",
    "episode_allowed",
    "unit_op",
    "legacy_v1_allowed",
    "requires_initial_revision",
    "terminal_in_batch",
    "revision_recoverable",
    "option_receipt_field",
})
BOOL_ROW_KEYS = (
    "episode_allowed",
    "unit_op",
    "legacy_v1_allowed",
    "requires_initial_revision",
    "terminal_in_batch",
    "revision_recoverable",
)


def validate_spec(data: dict) -> list[dict]:
    if not isinstance(data, dict) or type(data.get("schema")) is not int or data["schema"] != 1:
        raise ValueError("PROTOCOL_SCHEMA_MUST_BE_1")
    ops = data.get("operations")
    if not isinstance(ops, list) or not ops:
        raise ValueError("PROTOCOL_OPERATIONS_LIST_REQUIRED")
    seen_codes: set[int] = set()
    seen_macros: set[str] = set()
    seen_names: set[str] = set()
    for row in ops:
        if not isinstance(row, dict):
            raise ValueError("OPERATION_ROW_MUST_BE_OBJECT")
        unknown_keys = sorted(set(row) - ALLOWED_ROW_KEYS)
        if unknown_keys:
            raise ValueError(f"UNKNOWN_ROW_KEYS:{unknown_keys}")
        for bkey in BOOL_ROW_KEYS:
            if bkey in row and type(row[bkey]) is not bool:
                raise ValueError(f"NON_BOOL_FLAG:{bkey}:{row.get('name') or row.get('c_macro')}")
        code = row.get("opcode")
        macro = row.get("c_macro")
        name = row.get("name")
        if type(code) is not int or code <= 0:
            raise ValueError(f"INVALID_OPCODE:{code}")
        if not isinstance(macro, str) or not re.fullmatch(r"AA_[A-Z0-9_]+", macro):
            raise ValueError(f"INVALID_C_MACRO:{macro}")
        if code in seen_codes:
            raise ValueError(f"DUPLICATE_OPCODE:{code}")
        if macro in seen_macros:
            raise ValueError(f"DUPLICATE_C_MACRO:{macro}")
        seen_codes.add(code)
        seen_macros.add(macro)
        if name is not None:
            if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*", name):
                raise ValueError(f"INVALID_OP_NAME:{name}")
            if name in seen_names:
                raise ValueError(f"DUPLICATE_OP_NAME:{name}")
            seen_names.add(name)
        if row.get("unit_op") is True and row.get("revision_recoverable") is True:
            raise ValueError(f"UNIT_OP_CANNOT_BE_REVISION_RECOVERABLE:{name or macro}")
        if row.get("legacy_v1_allowed") is True and row.get("unit_op") is not True:
            raise ValueError(f"LEGACY_V1_ONLY_FOR_UNIT_OP:{name or macro}")
        orf = row.get("option_receipt_field")
        if orf is not None:
            if not (isinstance(orf, list) and len(orf) == 2 and all(isinstance(x, str) and x for x in orf)):
                raise ValueError(f"INVALID_OPTION_RECEIPT_FIELD:{name or macro}")
    max_code = max(seen_codes)
    missing = sorted(set(range(1, max_code + 1)) - seen_codes)
    if missing:
        raise ValueError(f"GAP_IN_OPCODES:{missing}")
    return sorted(ops, key=lambda r: int(r["opcode"]))


def render_c_header(ops: list[dict]) -> str:
    lines = [
        "/* AUTO-GENERATED FROM protocol/operations.json BY tools/gen_protocol.py */",
        "/* DO NOT EDIT BY HAND. Run `python tools/gen_protocol.py` to regenerate. */",
        "#pragma once",
        "",
    ]
    for row in ops:
        lines.append(f"#define {row['c_macro']} {int(row['opcode'])}u")
    lines.append("")
    unit_macros = [row["c_macro"] for row in ops if row.get("unit_op") is True]
    v2_only_macros = [row["c_macro"] for row in ops if row.get("unit_op") is True and row.get("legacy_v1_allowed") is not True]

    lines.append("static int AaMilitaryOperation(unsigned operation) {")
    lines.append("    switch (operation) {")
    for m in unit_macros:
        lines.append(f"    case {m}:")
    lines.append("        return 1;")
    lines.append("    default:")
    lines.append("        return 0;")
    lines.append("    }")
    lines.append("}")
    lines.append("")
    lines.append("static int AaUnitV2OnlyOperation(unsigned operation) {")
    lines.append("    switch (operation) {")
    for m in v2_only_macros:
        lines.append(f"    case {m}:")
    lines.append("        return 1;")
    lines.append("    default:")
    lines.append("        return 0;")
    lines.append("    }")
    lines.append("}")
    lines.append("")
    text = "\n".join(lines)
    text.encode("ascii")  # Enforce strictly ASCII C header
    return text


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate protocol/operations.json and generate/check C opcodes header.")
    parser.add_argument("--check", action="store_true", help="Verify generated header matches disk without writing")
    args = parser.parse_args()

    data = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    ops = validate_spec(data)
    rendered = render_c_header(ops)
    if args.check:
        if not OUT_HEADER.is_file():
            print(f"MISSING_GENERATED_HEADER:{OUT_HEADER}")
            return 1
        current = OUT_HEADER.read_text(encoding="ascii").replace("\r\n", "\n")
        if current != rendered:
            print(f"GENERATED_HEADER_OUT_OF_SYNC:{OUT_HEADER} (run `python tools/gen_protocol.py`)")
            return 1
        print(f"PROTOCOL_SYNC_OK opcodes=1..{len(ops)} unit_ops={sum(1 for r in ops if r.get('unit_op'))}")
        return 0
    OUT_HEADER.write_text(rendered, encoding="ascii", newline="\n")
    print(f"GENERATED {OUT_HEADER.relative_to(ROOT).as_posix()} ({len(ops)} opcodes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
