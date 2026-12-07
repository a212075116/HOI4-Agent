"""Single-source-of-truth protocol registry loader for HOI4-Agent-Bridge.

Loads `protocol/operations.json` once and exposes immutable operation tables shared by
`act.py`, `episode.py`, `batch_helpers.py`, and `player_session_recoverable.py` so
Python and C (`src/plugin/agent_bridge/opcodes_gen.h`) can never drift apart.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = next(
    (p for p in Path(__file__).resolve().parents if (p / "protocol" / "operations.json").is_file()),
    Path(__file__).resolve().parents[1],
)
PROTOCOL_PATH = ROOT / "protocol" / "operations.json"


def _load_protocol() -> dict:
    data = json.loads(PROTOCOL_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("operations"), list):
        raise ValueError("INVALID_PROTOCOL_OPERATIONS_JSON")
    return data


_DATA = _load_protocol()
_OPS: tuple[dict, ...] = tuple(_DATA["operations"])

OPCODE_BY_NAME: dict[str, int] = {
    row["name"]: int(row["opcode"])
    for row in _OPS
    if row.get("name")
}

ALL_ACT_OPERATIONS: tuple[str, ...] = tuple(
    row["name"] for row in sorted(_OPS, key=lambda r: int(r["opcode"])) if row.get("name")
)

EPISODE_ALLOWED_OPERATIONS: frozenset[str] = frozenset(
    row["name"] for row in _OPS if row.get("name") and row.get("episode_allowed") is True
)

UNIT_ALLOWED_OPERATIONS: frozenset[str] = frozenset(
    row["name"] for row in _OPS if row.get("name") and row.get("unit_op") is True
)

OPTION_RECEIPT_FIELDS: dict[str, tuple[str, str]] = {
    row["name"]: (str(row["option_receipt_field"][0]), str(row["option_receipt_field"][1]))
    for row in _OPS
    if row.get("name") and isinstance(row.get("option_receipt_field"), list) and len(row["option_receipt_field"]) == 2
}

REQUIRES_INITIAL_REVISION_OPERATIONS: frozenset[str] = frozenset(
    row["name"] for row in _OPS if row.get("name") and row.get("requires_initial_revision") is True
)

TERMINAL_BATCH_OPERATIONS: frozenset[str] = frozenset(
    row["name"] for row in _OPS if row.get("name") and row.get("terminal_in_batch") is True
) | frozenset(OPTION_RECEIPT_FIELDS)

REVISION_RECOVERY_OPERATIONS: frozenset[str] = frozenset(
    row["name"] for row in _OPS if row.get("name") and row.get("revision_recoverable") is True
)
