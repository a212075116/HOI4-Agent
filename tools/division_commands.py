"""Validated own-division quotes and binary request sidecars for the native bridge."""

import re
import struct

OPTIONS = "military.division_options"
RENAME = "military.unit_rename"
AWARD = "military.award_medal"
WRITES = (RENAME, AWARD)
OPERATIONS = (OPTIONS, *WRITES)
MAX_COST_RAW = 10**12
UINT64_MAX = 2**64 - 1
SPEC_HEADER = struct.Struct("<QQQQQQIIq")


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _unit_id(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{16}", value) and int(value, 16) != 0


def _quote_id(value):
    return (isinstance(value, str) and re.fullmatch("[1-9][0-9]{0,19}", value)
            and int(value) <= UINT64_MAX)


def _medal_key(value):
    return isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_.-]+", value)


def _name_bytes(name):
    if (not isinstance(name, str) or not name or len(name) > 96 or name != name.strip()
            or re.search(r"[\x00-\x1f\x7f-\x9f\u00a7\u2028\u2029]", name)):
        raise ValueError("DIVISION_NAME_INVALID")
    try:
        encoded = name.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("DIVISION_NAME_INVALID") from exc
    if len(encoded) > 96:
        raise ValueError("DIVISION_NAME_EXCEEDS_96_UTF8_BYTES")
    return encoded


def validate_spec(operation, spec):
    fields = {"quote_id", "name"} if operation == RENAME else {"quote_id", "entry", "medal", "key", "max_cost_raw"}
    if operation not in WRITES or not isinstance(spec, dict) or set(spec) != fields or not _quote_id(spec["quote_id"]):
        raise ValueError("DIVISION_SPEC_OR_QUOTE_ID_INVALID")
    if operation == RENAME:
        return _name_bytes(spec["name"])
    if (not _integer(spec["entry"], 1, 4096) or not _integer(spec["medal"], 1, 4096)
            or not _medal_key(spec["key"]) or not _integer(spec["max_cost_raw"], 0, MAX_COST_RAW)):
        raise ValueError("DIVISION_MEDAL_SPEC_INVALID")
    return b""


def encode_division_spec(operation, spec, request_id, instance, world, action_revision, full_unit):
    name = validate_spec(operation, spec)
    if (not all(_integer(v, 1, UINT64_MAX) for v in (request_id, instance, world, full_unit))
            or not _integer(action_revision, 0, UINT64_MAX) or int(spec["quote_id"]) >= request_id):
        raise ValueError("DIVISION_REQUEST_CONTEXT_INVALID")
    return SPEC_HEADER.pack(request_id, instance, world, action_revision, full_unit, int(spec["quote_id"]),
                            spec.get("entry", 0), spec.get("medal", 0), spec.get("max_cost_raw", 0)) + name


def _valid_context(context):
    return (isinstance(context, dict) and isinstance(context.get("session"), dict)
            and isinstance(context["session"].get("id"), str) and bool(context["session"]["id"])
            and isinstance(context.get("world"), dict)
            and _integer(context["world"].get("incarnation"), 1, UINT64_MAX)
            and _integer(context.get("action_revision"), 0, UINT64_MAX))


def validate_request(snapshot, unit, parameter, secondary):
    caps = snapshot.get("capabilities") if isinstance(snapshot, dict) else None
    if (not _valid_context(snapshot) or snapshot.get("mode") != "singleplayer"
            or not isinstance(snapshot.get("time"), dict) or snapshot["time"].get("paused") is not True
            or not isinstance(caps, dict) or not isinstance(caps.get("actions"), dict)
            or caps["actions"].get("available") is not True or not isinstance(caps.get("military"), dict)
            or caps["military"].get("full_unit_id_actions") is not True
            or caps["military"].get("available") is False):
        raise ValueError("DIVISION_COMMAND_UNAVAILABLE")
    if not _unit_id(unit) or not _integer(parameter, 0, 0) or not _integer(secondary, 0, 0):
        raise ValueError("DIVISION_UNIT_AND_ZERO_PARAMETERS_REQUIRED")


def validate_catalog(catalog, operation):
    if (not isinstance(catalog, dict) or catalog.get("available") is not True
            or not _integer(catalog.get("capability_catalog_version"), 1, 1)
            or not isinstance(catalog.get("supported_actions"), list)
            or operation not in catalog["supported_actions"]):
        raise ValueError("DIVISION_COMMAND_NOT_SUPPORTED")


def require_own_unit(military, unit):
    units = military.get("units") if isinstance(military, dict) else None
    if (not isinstance(units, list) or military.get("available") is False
            or sum(isinstance(row, dict) and row.get("id") == unit for row in units) != 1):
        raise ValueError("DIVISION_CURRENT_OWN_UNIT_REQUIRED")


def _indexed_rows(options, field):
    rows = options.get("entries" if field == "entry" else "medals")
    if not isinstance(rows, list) or len(rows) > 4096:
        raise ValueError("DIVISION_MEDAL_ROWS_INVALID")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or not _integer(row.get(field), 1, 4096) or row[field] in result:
            raise ValueError("DIVISION_MEDAL_INDEX_INVALID")
        result[row[field]] = row
    return result


def validate_division_quote(quote, snapshot, unit, request_id=None):
    """Reject stale or ambiguous quotes. Either subfeature may be unavailable."""
    context = quote.get("context") if isinstance(quote, dict) else None
    if (not _valid_context(snapshot) or not _valid_context(context)
            or any(context[k] != snapshot[k] for k in ("session", "world", "action_revision"))
            or not _unit_id(unit) or quote.get("unit") != unit or quote.get("available") is not True
            or not _quote_id(quote.get("quote_id"))
            or (request_id is not None and quote["quote_id"] != str(request_id))):
        raise ValueError("DIVISION_OPTIONS_REQUIRED_OR_STALE_OR_WRONG_UNIT")
    name = quote.get("name")
    if name is not None and (not isinstance(name, str) or not name or "\0" in name or len(name.encode("utf-8")) > 4096):
        raise ValueError("DIVISION_QUOTED_NAME_INVALID")
    options = quote.get("medal_options")
    if options is None or (isinstance(options, dict) and options.get("available") is False):
        return {}, {}
    if (not isinstance(options, dict) or options.get("available") is not True or options.get("unit") != unit
            or not _integer(options.get("scale"), 100000, 100000)
            or not _integer(options.get("political_power_raw"), -(2**63), 2**63 - 1)):
        raise ValueError("DIVISION_MEDAL_OPTIONS_INVALID")
    entries, medals = _indexed_rows(options, "entry"), _indexed_rows(options, "medal")
    keys = set()
    for row in medals.values():
        if (not _medal_key(row.get("key")) or row["key"] in keys
                or not _integer(row.get("cost_raw"), 0, 2**63 - 1)
                or ("ui_cost_raw" in row and not _integer(row["ui_cost_raw"], 0, row["cost_raw"]))
                or type(row.get("affordable")) is not bool):
            raise ValueError("DIVISION_MEDAL_QUOTE_INVALID")
        keys.add(row["key"])
    return entries, medals


def validate_division_decision(state, decision):
    operation = decision["operation"]
    unit = decision.get("unit")
    snapshot = state["snapshot"]
    validate_request(snapshot, unit, decision.get("parameter", 0), decision.get("secondary", 0))
    if (type(decision.get("world")) is not int or decision["world"] != snapshot["world"]["incarnation"]
            or type(decision.get("action_revision")) is not int
            or decision["action_revision"] != snapshot["action_revision"]):
        raise ValueError("DECISION_CONTEXT_MISMATCH")
    military = state.get("military")
    require_own_unit(military, unit)
    validate_catalog(military.get("division_commands"), operation)
    if operation == OPTIONS:
        if "division_spec" in decision:
            raise ValueError("DIVISION_SPEC_ONLY_FOR_RENAME_OR_MEDAL")
        return
    spec = decision.get("division_spec")
    validate_spec(operation, spec)
    quote = state.get("division_options")
    entries, medals = validate_division_quote(quote, snapshot, unit)
    if quote["quote_id"] != spec["quote_id"]:
        raise ValueError("DIVISION_QUOTE_ID_MISMATCH")
    if operation == RENAME:
        if quote.get("name") is None or spec["name"] == quote["name"]:
            raise ValueError("DIVISION_NAME_UNAVAILABLE_OR_UNCHANGED")
        return
    row = medals.get(spec["medal"])
    if (spec["entry"] not in entries or not row or row["key"] != spec["key"]
            or not row["affordable"] or row["cost_raw"] > spec["max_cost_raw"]
            or row["cost_raw"] > quote["medal_options"]["political_power_raw"]):
        raise ValueError("DIVISION_MEDAL_INELIGIBLE_OR_OVER_BUDGET")
