from campaign_slots import MAX_SLOT
import argparse
import ctypes
from ctypes import wintypes
import json
import struct

WIRE = struct.Struct("<IIIIQQQIIIIiiiiiIIIQIIQ")
GROUPS = ("core", "console", "bridge", "gamedate", "script", "var64", "array64", "achievement", "camera_write", "imports", "diag")
COUNTRY_REASONS = ("READY", "BINDING_UNAVAILABLE", "GETTER_CHANGED", "NOT_IN_GAME", "WORLD_UNAVAILABLE", "UNREADABLE", "NO_COUNTRY", "INCONSISTENT")
REASONS = ("READY", "UNSUPPORTED_BINDINGS", "MODE_UNAVAILABLE", "MULTIPLAYER_DISABLED", "WORLD_UNAVAILABLE", "NATIVE_FAULT", "DATE_UNAVAILABLE", "INCONSISTENT_READ", "LOAD_IN_PROGRESS", "LOAD_FAILED", "WORLD_EXITED")


def decode(raw, pid, instance, now, max_age=2000):
    if len(raw) != WIRE.size:
        raise ValueError("INVALID_SNAPSHOT_SIZE")
    magic, version, size, observed_pid, epoch, revision, published, thread, flags, reason, groups, date_raw, year, month, day, hour, country, country_reason, reserved, world, paused, time_reason, action_revision = WIRE.unpack(raw)
    if magic != 0x314F4148 or version != 3 or size != WIRE.size:
        raise ValueError("UNSUPPORTED_PROTOCOL")
    if observed_pid != pid or epoch != instance:
        raise ValueError("SESSION_MISMATCH")
    if not revision or not thread or reason >= len(REASONS) or flags & ~4294967295 or country_reason >= len(COUNTRY_REASONS) or reserved:
        raise ValueError("INVALID_SNAPSHOT")
    if published > now or now - published > max_age:
        raise ValueError("SNAPSHOT_STALE")
    if flags & 2 and not flags & 4:
        raise ValueError("INVALID_MODE_SNAPSHOT")
    if flags & (32768|65536) and not flags & 64:
        raise ValueError("INVALID_CAMPAIGN_SNAPSHOT")
    if flags & 1048576 and not flags & 32768:
        raise ValueError("INVALID_CAMPAIGN_CATALOG_SNAPSHOT")
    if flags & 262144 and not flags & 4096:
        raise ValueError("INVALID_CANCEL_SNAPSHOT")
    if flags & 131072 and not flags & 4096:
        raise ValueError("INVALID_ORDINARY_MOVE_SNAPSHOT")
    if flags & 8192 and not flags & 4096:
        raise ValueError("INVALID_SNAPSHOT")
    available = bool(flags & 1)
    if not available and reason == 0:
        raise ValueError("INVALID_DATE_SNAPSHOT")
    if available and (flags & 7 != 7 or reason != 0 or date_raw < 0 or not (1 <= year <= 9999 and 1 <= month <= 12 and 1 <= day <= 31 and 1 <= hour <= 24)):
        raise ValueError("INVALID_DATE_SNAPSHOT")
    has_country = bool(flags & 8)
    if has_country and (not available or country_reason != 0 or not 0 < country <= 0x7fffffff):
        raise ValueError("INVALID_COUNTRY_SNAPSHOT")
    if not has_country and (country or country_reason == 0):
        raise ValueError("INVALID_COUNTRY_SNAPSHOT")
    has_world = bool(flags & 16)
    has_time = bool(flags & 32)
    has_actions = bool(flags & 64)
    # A validated pending-event choice must remain available while other actions are blocked.
    event_choice = bool(flags & 2097152 and flags & 128 and flags & 2 and has_time and paused == 1)
    if has_world != bool(world) or has_world and not has_country:
        raise ValueError("INVALID_WORLD_SNAPSHOT")
    if flags & 2147483648 and not flags & 1073741824:raise ValueError("INVALID_DIPLOMACY_STOP_SNAPSHOT")
    if flags & 1073741824 and not flags & 524288:raise ValueError("INVALID_DIPLOMACY_SNAPSHOT")
    if flags & 536870912 and not flags & 4096:raise ValueError("INVALID_UNIT_LOGISTICS_SNAPSHOT")
    if flags & 268435456 and not flags & 134217728:raise ValueError("INVALID_EXERCISE_SNAPSHOT")
    if flags & 134217728 and not flags & 4096:raise ValueError("INVALID_FULL_UNIT_ID_SNAPSHOT")
    if flags & 67108864 and not flags & 33554432:raise ValueError("INVALID_DEPLOYMENT_SNAPSHOT")
    if flags & 33554432 and not flags & 4096:raise ValueError("INVALID_TRAINING_SNAPSHOT")
    if flags & 16777216 and not flags & 8388608:raise ValueError("INVALID_TRADE_MANAGE_SNAPSHOT")
    if flags & 8388608 and not flags & 1024:raise ValueError("INVALID_TRADE_SNAPSHOT")
    if flags & 4194304 and not flags & 524288:raise ValueError("INVALID_ADVISOR_SNAPSHOT")
    if flags & (256|512|1024|2048|4096|8192|16384|524288|2097152|4194304|8388608|16777216|33554432|67108864|134217728|268435456|536870912|1073741824|2147483648) and not has_world:
        raise ValueError("INVALID_RESEARCH_SNAPSHOT")
    if has_time and (not has_world or paused > 1 or time_reason):
        raise ValueError("INVALID_TIME_SNAPSHOT")
    if (flags & 128 and not has_time) or (has_actions and (not has_time or not flags & 128)):
        raise ValueError("INVALID_ACTION_SNAPSHOT")
    return {
        "ok": True, "protocol": "hoi4-agent-observation-v3", "read_only": True,
        "session": {"id": str(pid) + "-" + format(instance, "016x"), "scope": "publisher_process", "pid": pid},
        "state_revision": revision, "published_ms": published, "action_revision": action_revision, "action_revision_scope": "observed_player_time_research_construction_production_focus_military_neighbors_inventory_politics_events_advisors_trade_contracts_peace", "revision_scope": "publication", "sample_age_ms": now - published,
        "status": REASONS[reason], "capture_thread": thread,
        "mode": "singleplayer" if flags & 2 else "multiplayer" if flags & 4 else "unknown",
        "world": {"incarnation": world, "scope": "observed_entry_load_or_validated_idle_gap"} if has_world else None,
        "time": {"paused": bool(paused)} if has_time else None,
        "state": {"date": {"raw": date_raw, "year": year, "month": month, "day": day, "hour": hour, "hour_convention": "game_1_to_24"} if available else None, "player_country": {"id": country, "id_kind": "native_country_tag", "tag": None} if has_country else None},
        "capabilities": {"training":{"deploy_available":bool(flags & 67108864) and has_actions,"available":bool(flags & 33554432),"start_available":bool(flags & 33554432) and has_actions},"trade":{"modify_available":bool(flags & 16777216) and has_actions,"cancel_available":bool(flags & 16777216) and has_actions,"available":bool(flags & 8388608),"import_available":bool(flags & 8388608) and has_actions},"events":{"time_interrupt_available":bool(flags & 2097152) and has_actions,"available":bool(flags & 2097152),"choose_available":event_choice},"politics": {"advisors_available":bool(flags & 4194304) and has_actions,"available":bool(flags & 524288),"select_law_available":bool(flags & 524288) and has_actions},"date": {"available": available, "reason": REASONS[reason]},
                         "player_country": {"available": has_country, "reason": COUNTRY_REASONS[country_reason]},
                         "world_session": {"available": has_world, "reason": "OBSERVED_NATIVE_INCARNATION" if has_world else "WORLD_UNAVAILABLE", "coverage": "initial_entry_file_load_or_validated_idle_gap; menu_unload_unverified"},
                         "time_observation": {"available": has_time, "reason": "READY" if has_time else "TIME_BINDING_OR_WORLD_UNAVAILABLE" if time_reason!=2 else "NATIVE_FAULT"},
                         "campaign": {"catalog_available":bool(flags & 1048576),"slot_range":{"min":1,"max":MAX_SLOT if flags & 1048576 else 8},"save_available": bool(flags & 32768), "load_available": bool(flags & 65536), "slots": list(range(1,9)) if flags & (32768|65536) else [], "overwrite": False},
                         "inventory": {"available": bool(flags & 16384), "reason": "NATIVE_OWN_PRODUCTION_POOL" if flags & 16384 else "INVENTORY_BINDING_UNAVAILABLE"},
                         "diplomacy": {"available":bool(flags & 1073741824),"improve_available":bool(flags & 1073741824) and has_actions and bool(groups & (1 << 2)),"stop_available":bool(flags & 2147483648) and has_actions},
                         "military": {"unit_logistics_available":bool(flags & 536870912),"exercise_available":bool(flags & 268435456) and has_actions,"army_create_available":bool(flags & 268435456) and has_actions,"full_unit_id_actions":bool(flags & 134217728) and has_actions,"available": bool(flags & 4096), "cancel_available": bool(flags & 262144) and has_actions, "ordinary_orders_available": bool(flags & 131072) and has_actions, "orders_available": bool(flags & 8192) and has_actions, "orders_reason": "NORMAL_NATIVE_REDEPLOY" if flags & 8192 else "NATIVE_BINDING_UNAVAILABLE"},
                "focus": {"available": bool(flags & 2048), "select_available": bool(flags & 2048) and has_actions},
                         "production": {"available": bool(flags & 1024), "assign_available": bool(flags & 1024) and has_actions, "create_available": bool(flags & 1024) and has_actions and bool(groups & (1 << 2))},
                         "construction": {"available": bool(flags & 512), "queue_available": bool(flags & 512) and has_actions},
                         "research": {"available": bool(flags & 256), "reason": "NATIVE_CURRENT_COUNTRY" if flags & 256 else "UNAVAILABLE", "start_available": bool(flags & 256) and has_actions},
                         "time_control": {"available": has_actions, "reason": "TYPED_LOCAL_TIME_ENDPOINT" if has_actions else "NATIVE_CONTROL_BLOCKED" if has_time and not flags & 128 else "DISABLED_OR_UNAVAILABLE"},
                         "actions": {"available": has_actions, "reason": "TYPED_NORMAL_ACTIONS_OPT_IN" if has_actions else "EVENT_CHOICE_ONLY" if event_choice else "DISABLED_OR_UNAVAILABLE", "queries": (["research.observe"] if flags & 256 else []) + (["construction.observe"] if flags & 512 else []) + (["production.observe"] if flags & 1024 else [])+(["focus.observe"] if flags & 2048 else [])+(["military.observe"] if flags & 4096 else [])+(["inventory.observe"] if flags & 16384 else [])+(["politics.observe"] if flags & 524288 else [])+(["campaign.observe"] if flags & 1048576 else [])+(["events.observe"] if flags & 2097152 else []), "allowed": ((["time.pause", "time.wait"] if not (groups & (1 << 2)) else ["time.pause", "time.advance"]) if has_actions else []) + (["research.start"] if flags & 256 and has_actions else []) + (["construction.queue"] if flags & 512 and has_actions else []) + ((["production.assign", "production.create"] if groups & (1 << 2) else ["production.assign"]) if flags & 1024 and has_actions else [])+(["focus.select"] if flags & 2048 and has_actions else [])+(["military.redeploy"] if flags & 8192 and has_actions else [])+(["campaign.save"] if flags & 32768 else [])+(["campaign.load"] if flags & 65536 else [])+(["military.move","military.attack"] if flags & 131072 and has_actions else [])+(["military.cancel"] if flags & 262144 and has_actions else [])+(["politics.select_law"] if flags & 524288 and has_actions else [])+(["events.choose"] if event_choice else [])+(["politics.appoint_advisor"] if flags & 4194304 and has_actions else [])+(["trade.import"] if flags & 8388608 and has_actions else [])+(["trade.modify","trade.cancel"] if flags & 16777216 and has_actions else [])+(["military.train"] if flags & 33554432 and has_actions else [])+(["military.deploy"] if flags & 67108864 and has_actions else [])+(["military.army_create","military.exercise"] if flags & 268435456 and has_actions else [])+(["diplomacy.improve_relations"] if flags & 1073741824 and has_actions and groups & (1 << 2) else [])+(["diplomacy.justify_state"] if flags & 1073741824 and has_actions and not (groups & (1 << 2)) else [])+(["diplomacy.stop_improving"] if flags & 2147483648 and has_actions else [])},
                         "native_groups": {name: bool(groups & (1 << index)) for index, name in enumerate(GROUPS)}}}


def observe(pid, max_age=2000):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenFileMappingW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.OpenFileMappingW.restype = wintypes.HANDLE
    kernel.MapViewOfFile.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t)
    kernel.MapViewOfFile.restype = ctypes.c_void_p
    kernel.UnmapViewOfFile.argtypes = (ctypes.c_void_p,)
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
    kernel.GetTickCount64.restype = ctypes.c_ulonglong
    process = kernel.OpenProcess(0x1000 | 0x100000, False, pid)
    mapping, view = None, None
    try:
        if not process or kernel.WaitForSingleObject(process, 0) != 258:
            raise ValueError("PROCESS_UNAVAILABLE")
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(process, *(ctypes.byref(t) for t in times)):
            raise ValueError("PROCESS_IDENTITY_UNAVAILABLE")
        instance = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        mapping = kernel.OpenFileMappingW(4, False, "Local\\HOI4-Agent-Bridge-observation-v3-" + str(pid))
        if not mapping:
            raise ValueError("BRIDGE_NOT_AVAILABLE")
        view = kernel.MapViewOfFile(mapping, 4, 0, 0, 120)
        if not view:
            raise ValueError("BRIDGE_MAPPING_UNREADABLE")
        for _ in range(8):
            before = struct.unpack("<I", ctypes.string_at(view, 4))[0]
            if before & 1:
                continue
            raw = ctypes.string_at(view + 8, WIRE.size)
            after = struct.unpack("<I", ctypes.string_at(view, 4))[0]
            if before == after and not after & 1:
                if kernel.WaitForSingleObject(process, 0) != 258:
                    raise ValueError("PROCESS_EXITED")
                return decode(raw, pid, instance, kernel.GetTickCount64(), max_age)
        raise ValueError("SNAPSHOT_BUSY")
    finally:
        if view:
            kernel.UnmapViewOfFile(view)
        if mapping:
            kernel.CloseHandle(mapping)
        if process:
            kernel.CloseHandle(process)


def positive_pid(text):
    value = int(text)
    if not 0 < value < 2**32:
        raise argparse.ArgumentTypeError("PID outside DWORD range")
    return value


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Read structured snapshots only; no game actions or visual input")
    parser.add_argument("--pid", type=positive_pid, required=True)
    args = parser.parse_args()
    try:
        result = observe(args.pid)
    except (OSError, ValueError) as error:
        result = {"ok": False, "error": str(error), "read_only": True}
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(0 if result["ok"] else 1)
