"""Server-side loop, spin, thrashing, and stagnation detector for MCP agents.

Tracks recent action attempts in a sliding window and surfaces concise,
actionable critique hints when the agent repeats rejected actions, spins on
zero-hour time waits, thrashes commander/factory assignments, or stagnates at
a single game date. Pure Python standard library only.
"""

from collections import deque


REJECTION_STATUSES = frozenset({
    "rejected",
    "locally_rejected",
    "failed_no_resend",
    "failed",
    "error",
})

TIME_WAIT_OPS = frozenset({
    "time.wait",
    "time.advance",
})

COMMANDER_THRASH_OPS = frozenset({
    "military.army_leader_assign",
    "army_leader_assign",
    "military.army_group_leader_assign",
    "army_group_leader_assign",
})

FACTORY_THRASH_OPS = frozenset({
    "production.assign",
})

THRASH_OPS = COMMANDER_THRASH_OPS | FACTORY_THRASH_OPS

_PATTERN_PRIORITY = {
    "STAGNATION_AT_SAME_DATE": 4,
    "NOOP_TIME_WAIT_SPIN": 3,
    "COMMANDER_OR_FACTORY_THRASHING": 2,
    "REPEAT_REJECTION_LOOP": 1,
}

_SEVERITY_RANK = {
    "warning": 1,
    "critical": 2,
}


def _normalize_param(value):
    return 0 if value is None else value


def _normalize_unit(unit):
    if unit is None:
        return None
    text = str(unit).strip()
    return text or None


def _is_rejection(entry):
    return entry["status"] in REJECTION_STATUSES


def _is_stagnation_failure(entry):
    if entry["status"] in REJECTION_STATUSES:
        return True
    if entry["status"] == "noop_blocked" and (entry["observed_hours"] or 0) <= 0:
        return True
    return False


def _is_noop_wait(entry):
    if entry["operation"] not in TIME_WAIT_OPS:
        return False
    if (entry["observed_hours"] or 0) > 0:
        return False
    if entry["status"] == "noop_blocked":
        return True
    if entry["status"] in REJECTION_STATUSES or entry["status"] == "stopped":
        return True
    return False


class LoopDetector:
    """Sliding-window detector for repeated rejections, wait spins, thrashing, and stagnation."""

    def __init__(self, window_size=32):
        size = int(window_size)
        if size < 1:
            raise ValueError("WINDOW_SIZE_MUST_BE_POSITIVE")
        self.window_size = size
        self._window = deque(maxlen=size)
        self._total_attempts = 0
        self._total_rejections = 0

    def reset(self):
        """Clear recorded attempt history and lifetime counters."""
        self._window.clear()
        self._total_attempts = 0
        self._total_rejections = 0

    def record_attempt(
        self,
        *,
        operation,
        parameter=0,
        secondary=0,
        unit=None,
        status="ok",
        code=None,
        error=None,
        date_raw=None,
        action_revision=None,
        observed_hours=0,
    ):
        """Record one dispatched or locally rejected action attempt."""
        op = str(operation or "").strip()
        if not op:
            raise ValueError("OPERATION_REQUIRED")
        norm_status = str(status or "ok").strip().lower()
        try:
            hours = int(observed_hours or 0)
        except (TypeError, ValueError):
            hours = 0

        entry = {
            "operation": op,
            "parameter": _normalize_param(parameter),
            "secondary": _normalize_param(secondary),
            "unit": _normalize_unit(unit),
            "status": norm_status,
            "code": str(code).strip() if code is not None and str(code).strip() else None,
            "error": str(error).strip() if error is not None and str(error).strip() else None,
            "date_raw": date_raw,
            "action_revision": action_revision,
            "observed_hours": hours,
        }
        self._window.append(entry)
        self._total_attempts += 1
        if _is_rejection(entry):
            self._total_rejections += 1

    def _active_date_entries(self):
        """Return recent entries belonging to the current date_raw (or since last time advance)."""
        entries = list(self._window)
        if not entries:
            return entries, None
        current_date = entries[-1]["date_raw"]
        if current_date is not None:
            same_date = [e for e in entries if e["date_raw"] == current_date]
            return same_date, current_date

        # When date_raw is omitted, isolate entries since the last positive hour advance.
        out = []
        for e in reversed(entries):
            if (e["observed_hours"] or 0) > 0:
                break
            out.append(e)
        out.reverse()
        return out, None

    def _detect_repeat_rejection(self, entries, current_date):
        """Detect identical (operation, parameter, secondary, unit) repeated rejections."""
        same_date_entries, _ = self._active_date_entries()
        # Same-date cumulative rejections since the key's last success at current_date.
        same_date_counts = {}
        same_date_last = {}
        for e in same_date_entries:
            if e["operation"] in TIME_WAIT_OPS and e["status"] == "noop_blocked":
                # Pure noop time.wait blocks are diagnosed more specifically by NOOP_TIME_WAIT_SPIN.
                continue
            key = (e["operation"], e["parameter"], e["secondary"], e["unit"])
            if _is_rejection(e):
                same_date_counts[key] = same_date_counts.get(key, 0) + 1
                same_date_last[key] = e
            elif e["status"] in ("ok", "completed"):
                same_date_counts.pop(key, None)
                same_date_last.pop(key, None)

        best = None
        for key, cnt in same_date_counts.items():
            if cnt >= 2:
                sev = "critical" if cnt >= 3 else "warning"
                cand = (
                    _SEVERITY_RANK[sev],
                    cnt,
                    {
                        "code": "REPEAT_REJECTION_LOOP",
                        "severity": sev,
                        "count": cnt,
                        "key": key,
                        "last": same_date_last[key],
                        "same_date": True,
                    },
                )
                if best is None or (cand[0], cand[1]) > (best[0], best[1]):
                    best = cand

        # Also catch trailing consecutive rejections of the same key across date changes (>= 3).
        if entries:
            tail = entries[-1]
            if _is_rejection(tail) and not (tail["operation"] in TIME_WAIT_OPS and tail["status"] == "noop_blocked"):
                tail_key = (tail["operation"], tail["parameter"], tail["secondary"], tail["unit"])
                streak = 0
                for e in reversed(entries):
                    ekey = (e["operation"], e["parameter"], e["secondary"], e["unit"])
                    if ekey == tail_key and _is_rejection(e):
                        streak += 1
                    else:
                        break
                if streak >= 3:
                    sev = "critical" if streak >= 4 else "warning"
                    cand = (
                        _SEVERITY_RANK[sev],
                        streak,
                        {
                            "code": "REPEAT_REJECTION_LOOP",
                            "severity": sev,
                            "count": streak,
                            "key": tail_key,
                            "last": tail,
                            "same_date": tail["date_raw"] == current_date,
                        },
                    )
                    if best is None or (cand[0], cand[1]) > (best[0], best[1]):
                        best = cand

        if best is None:
            return None

        info = best[2]
        op, param, sec, unit = info["key"]
        last = info["last"]
        err_code = last.get("code") or last.get("error") or last.get("status")
        unit_note = f", unit={unit}" if unit else ""
        summary = (
            f"Repeatedly rejected {op}(parameter={param}, secondary={sec}{unit_note}) "
            f"{info['count']}x (last code={err_code})."
        )
        critique_hint = _critique_for_rejection(op, err_code)
        return {
            "code": "REPEAT_REJECTION_LOOP",
            "severity": info["severity"],
            "count": info["count"],
            "summary": summary,
            "critique_hint": critique_hint,
            "details": {
                "operation": op,
                "parameter": param,
                "secondary": sec,
                "unit": unit,
                "last_error_code": err_code,
                "date_raw": current_date,
            },
        }

    def _detect_noop_wait_spin(self, same_date_entries, current_date):
        """Detect consecutive time.wait/time.advance advancing 0h at the same date_raw."""
        streak = 0
        last = None
        for e in reversed(same_date_entries):
            if _is_noop_wait(e):
                streak += 1
                if last is None:
                    last = e
            elif e["operation"] not in TIME_WAIT_OPS and _is_stagnation_failure(e):
                # Intermediate rejected action did not change game state; keep inspecting wait streak.
                continue
            else:
                break

        if streak < 2 or last is None:
            return None

        sev = "critical" if streak >= 3 else "warning"
        err_code = last.get("code") or last.get("error") or last.get("status")
        summary = (
            f"{last['operation']}(parameter={last['parameter']}) spun {streak}x with 0h progress "
            f"at date_raw={current_date} (last code={err_code})."
        )
        critique_hint = (
            "Time did not advance (0h). Inspect alerts.all_blocking_gates, pending_events, and "
            "blocked_by in the receipt; resolve all blocking gates (idle factories, unassigned divisions/"
            "commanders, unread briefing, or event choices) before calling time.wait again."
        )
        return {
            "code": "NOOP_TIME_WAIT_SPIN",
            "severity": sev,
            "count": streak,
            "summary": summary,
            "critique_hint": critique_hint,
            "details": {
                "operation": last["operation"],
                "parameter": last["parameter"],
                "last_error_code": err_code,
                "date_raw": current_date,
            },
        }

    def _detect_thrashing(self, same_date_entries, current_date):
        """Detect >= 3 executed operations on the same commander target or production line at one date_raw."""
        counts = {}
        last_by_key = {}
        for e in same_date_entries:
            op = e["operation"]
            if op not in THRASH_OPS or e["status"] not in ("ok", "completed"):
                continue
            key = (op, e["parameter"])
            counts[key] = counts.get(key, 0) + 1
            last_by_key[key] = e

        best = None
        for key, cnt in counts.items():
            if cnt >= 3:
                sev = "critical" if cnt >= 4 else "warning"
                cand = (_SEVERITY_RANK[sev], cnt, key, last_by_key[key], sev)
                if best is None or (cand[0], cand[1]) > (best[0], best[1]):
                    best = cand

        if best is None:
            return None

        _, cnt, (op, param), last, sev = best
        if op in COMMANDER_THRASH_OPS:
            summary = (
                f"Commander assignment thrashing on {op}(parameter={param}) {cnt}x "
                f"at date_raw={current_date}."
            )
            critique_hint = (
                "Reassigning commanders triggers a 14-day assignment cooldown and leaves armies unled. "
                "Query military.army_leader_options once, pick an unassigned commander "
                "(assigned_army_ref=='0000000000000000', cooldown_status=='no_cooldown'), and keep them assigned."
            )
        else:
            summary = (
                f"Production line thrashing on {op}(parameter={param}) {cnt}x "
                f"at date_raw={current_date}."
            )
            critique_hint = (
                "Repeatedly reallocating factories on the same production line destroys production efficiency. "
                "Compute the final NEW TOTAL factory count (0..max_factories from defines; 0 deletes the line) once per line rather than tweaking repeatedly."
            )
        return {
            "code": "COMMANDER_OR_FACTORY_THRASHING",
            "severity": sev,
            "count": cnt,
            "summary": summary,
            "critique_hint": critique_hint,
            "details": {
                "operation": op,
                "parameter": param,
                "secondary": last.get("secondary"),
                "date_raw": current_date,
            },
        }

    def _detect_stagnation(self, same_date_entries, current_date):
        """Detect >= 8 failures/rejections accumulated at the same date_raw without advancing time."""
        failures = [e for e in same_date_entries if _is_stagnation_failure(e)]
        cnt = len(failures)
        if cnt < 8:
            return None
        last = failures[-1]
        err_code = last.get("code") or last.get("error") or last.get("status")
        summary = (
            f"Stagnated at date_raw={current_date} with {cnt} rejected/failed attempts and 0h advanced "
            f"(last={last['operation']} param={last['parameter']} code={err_code})."
        )
        critique_hint = (
            "Run hoi4_observe_digest(full_refresh=True) to resynchronize full state and follow a "
            "loop_recovery_critique pass: check alerts.all_blocking_gates, verify valid IDs/prerequisites, "
            "and abandon the failing action chain."
        )
        return {
            "code": "STAGNATION_AT_SAME_DATE",
            "severity": "critical",
            "count": cnt,
            "summary": summary,
            "critique_hint": critique_hint,
            "details": {
                "operation": last["operation"],
                "parameter": last["parameter"],
                "last_error_code": err_code,
                "date_raw": current_date,
            },
        }

    def analyze(self):
        """Return compact alert dict if any loop/spin/thrash/stagnation is active, else None."""
        entries = list(self._window)
        if not entries:
            return None
        same_date_entries, current_date = self._active_date_entries()

        findings = []
        for finding in (
            self._detect_stagnation(same_date_entries, current_date),
            self._detect_noop_wait_spin(same_date_entries, current_date),
            self._detect_thrashing(same_date_entries, current_date),
            self._detect_repeat_rejection(entries, current_date),
        ):
            if finding is not None:
                findings.append(finding)

        if not findings:
            return None

        findings.sort(
            key=lambda f: (
                _SEVERITY_RANK[f["severity"]],
                _PATTERN_PRIORITY[f["code"]],
                f["count"],
            ),
            reverse=True,
        )
        primary = findings[0]
        return {
            "code": primary["code"],
            "severity": primary["severity"],
            "count": primary["count"],
            "summary": primary["summary"],
            "critique_hint": primary["critique_hint"],
            "detected_patterns": [f["code"] for f in findings],
            "details": {
                **primary["details"],
                "pattern_counts": {f["code"]: f["count"] for f in findings},
            },
        }

    def to_dict(self):
        """Return lightweight statistics and the currently active loop warning (if any)."""
        return {
            "window_size": self.window_size,
            "window_count": len(self._window),
            "total_attempts": self._total_attempts,
            "total_rejections": self._total_rejections,
            "active_warning": self.analyze(),
        }


def _critique_for_rejection(operation, err_code):
    """Build targeted recovery advice based on the rejected operation and error code."""
    err_upper = str(err_code or "").upper()
    if "STALE" in err_upper or "REVISION" in err_upper:
        return (
            "State revision is stale. Call hoi4_observe_digest(full_refresh=True) before retrying "
            "with fresh state and action_revision."
        )
    if "BLOCK" in err_upper or "GATE" in err_upper or operation in TIME_WAIT_OPS:
        return (
            "Resolve all alerts.all_blocking_gates (idle factories, unassigned commanders/divisions, "
            "pending events, unread briefing) before advancing time."
        )
    if operation in COMMANDER_THRASH_OPS or "LEADER" in err_upper or "COMMANDER" in err_upper:
        return (
            "Pick an unassigned commander (assigned_army_ref=='0000000000000000', "
            "cooldown_status=='no_cooldown') from military.army_leader_options instead of reusing an occupied leader."
        )
    if operation.startswith("production."):
        return (
            "Call hoi4_inspect_domain('production') to verify valid line indices, available military "
            "factories, and mil_supported=true equipment choices; pass NEW TOTAL factories (0..max_factories from defines; 0 deletes the line) to production.assign."
        )
    if operation.startswith("military."):
        return (
            "Inspect military domain/cached *_options via hoi4_inspect_domain('military') to verify "
            "fresh unit IDs, army indices, and legal targets before retrying."
        )
    return (
        f"Stop repeating {operation} with identical parameters; call hoi4_observe_digest(full_refresh=True) "
        "and resolve alerts.all_blocking_gates or inspect the target domain for valid parameters."
    )
