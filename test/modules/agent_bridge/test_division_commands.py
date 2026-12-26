"""Offline validation and request binding for own-division names and honors."""

from contextlib import contextmanager
import copy
import json
import struct
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))

import act
import episode
import mcp_server
import player_session


UNIT = "abcdef0100000033"
OTHER = "abcdefff00000033"
OPTIONS, RENAME, AWARD = "military.division_options", "military.unit_rename", "military.award_medal"
COMMANDS = (OPTIONS, RENAME, AWARD)
COST = 2_500_000


def _state():
    context = {"session": {"id": "7-0000000000000001"}, "world": {"incarnation": 2}, "action_revision": 3}
    return {
        "snapshot": {
            **copy.deepcopy(context), "mode": "singleplayer", "time": {"paused": True},
            "state": {"player_country": {"id": 1}, "date": {"raw": 100}},
            "capabilities": {"military": {"available": True, "full_unit_id_actions": True},
                             "actions": {"available": True, "allowed": list(COMMANDS)}},
        },
        "military": {
            "available": True, "country_id": 1, "units": [{"id": UNIT}, {"id": OTHER}],
            "division_commands": {"available": True, "capability_catalog_version": 1,
                                  "supported_actions": list(COMMANDS)},
        },
        "division_options": {
            "context": context, "quote_id": "12345", "unit": UNIT, "available": True, "name": "原名",
            "medal_options": {
                "available": True, "unit": UNIT, "scale": 100_000, "political_power_raw": 3_000_000,
                "entries": [{"entry": 1}],
                "medals": [{"medal": 1, "key": "iron_cross", "cost_raw": COST, "affordable": True}],
            },
        },
    }


def _decision(op, **fields):
    dec = {"operation": op, "unit": UNIT, "world": 2, "action_revision": 3,
           "parameter": 0, "secondary": 0, "reason": "division command test"}
    if op == RENAME:
        dec["division_spec"] = {"name": "第 3 装甲师", "quote_id": "12345"}
    if op == AWARD:
        dec["division_spec"] = {"entry": 1, "medal": 1, "key": "iron_cross",
                                "max_cost_raw": COST, "quote_id": "12345"}
    if fields:
        dec["division_spec"].update(fields)
    return dec


class DivisionCommandTests(unittest.TestCase):
    def reject(self, state, decision):
        with self.assertRaises(ValueError):
            episode.validate_decision(state, decision)

    def test_mcp_preserves_full_unit_and_specs_and_fills_current_context(self):
        runtime = mcp_server.Hoi4McpRuntime()
        for op in COMMANDS:
            expected = _decision(op)
            raw = {k: v for k, v in expected.items() if k not in ("world", "action_revision")}
            state = _state()
            if op == OPTIONS:
                del state["division_options"]
            dec = runtime._normalize_decision(raw, state["snapshot"])
            self.assertEqual(dec, expected)
            self.assertEqual(episode.validate_decision(state, dec), (op, 0, 0))

    def test_legacy_or_missing_capabilities_reject_all_three_commands(self):
        for op in COMMANDS:
            for section, field, value in (
                ("military", "division_commands", {}),
                ("military.division_commands", "available", False),
                ("military.division_commands", "capability_catalog_version", 2),
                ("military.division_commands", "capability_catalog_version", True),
                ("military.division_commands", "supported_actions", [other for other in COMMANDS if other != op]),
                ("snapshot", "mode", "multiplayer"),
                ("snapshot.time", "paused", False),
                ("snapshot.capabilities.military", "full_unit_id_actions", False),
                ("snapshot.capabilities.actions", "available", False),
            ):
                with self.subTest(op=op, section=section, field=field, value=value):
                    state = _state()
                    obj = state
                    for key in section.split("."):
                        obj = obj[key]
                    obj[field] = value
                    self.reject(state, _decision(op))

    def test_own_unit_and_zero_parameters_required(self):
        for op in COMMANDS:
            for unit in ("0" * 16, UNIT.upper(), UNIT[-8:], "0123456700000033", None):
                with self.subTest(op=op, unit=unit):
                    self.reject(_state(), dict(_decision(op), unit=unit))
            for field in ("parameter", "secondary"):
                for value in (1, False):
                    self.reject(_state(), dict(_decision(op), **{field: value}))

    def test_spec_is_required_exclusively_on_the_two_mutations(self):
        for op in (RENAME, AWARD):
            dec = _decision(op)
            for field in dec["division_spec"]:
                partial = copy.deepcopy(dec)
                del partial["division_spec"][field]
                self.reject(_state(), partial)
            del dec["division_spec"]
            self.reject(_state(), dec)
            self.reject(_state(), _decision(op, unexpected=True))
        for op in (OPTIONS, "military.cancel"):
            self.reject(_state(), dict(_decision(op), division_spec=_decision(RENAME)["division_spec"]))

    def test_quote_cannot_cross_units_sessions_worlds_or_revisions(self):
        for op in (RENAME, AWARD):
            state = _state()
            self.reject(state, dict(_decision(op), unit=OTHER))
            for field, value in (("session", {"id": "old"}), ("world", {"incarnation": 1}), ("action_revision", 2)):
                with self.subTest(op=op, field=field):
                    stale = copy.deepcopy(state)
                    stale["division_options"]["context"][field] = value
                    self.reject(stale, _decision(op))
            state["division_options"]["quote_id"] = "12346"
            self.reject(state, _decision(op))
            state["division_options"]["available"] = False
            self.reject(state, _decision(op, quote_id="12346"))
            del state["division_options"]
            self.reject(state, _decision(op))

    def test_malformed_quote_id_rejected_even_when_both_sides_match(self):
        for token in ("", "0", "012345", "-1", "12345\n", str(2**64), 12345, True, None):
            state = _state()
            state["division_options"]["quote_id"] = token
            with self.subTest(token=token):
                self.reject(state, _decision(RENAME, quote_id=token))

    def test_quote_and_spending_limits_are_inclusive(self):
        state = _state()
        token = str(2**64 - 1)
        state["division_options"]["quote_id"] = token
        dec = _decision(AWARD, quote_id=token, max_cost_raw=10**12)
        self.assertEqual(episode.validate_decision(state, dec), (AWARD, 0, 0))
        self.reject(state, _decision(AWARD, quote_id=token, max_cost_raw=10**12 + 1))

    def test_name_limit_is_utf8_bytes_and_independent_of_medal_availability(self):
        state = _state()
        state["division_options"]["medal_options"] = {"available": False}
        for name in ("A", "第 3 装甲师", "A" * 96, "师" * 32):
            self.assertEqual(episode.validate_decision(state, _decision(RENAME, name=name)), (RENAME, 0, 0))
        for name in ("", "原名", "A" * 97, "师" * 32 + "a", "a\x00b", "a\tb", "a\nb", "a\x7fb", "a\x85b",
                     "a\u2028b", "a\u2029b", "§R", " name", "name ", "\u3000师", "\ud800", 7, None):
            with self.subTest(name=name):
                self.reject(state, _decision(RENAME, name=name))

    def test_medal_requires_the_exact_history_entry_key_and_quoted_medal(self):
        for field, values in (("entry", [0, 2, True, 1.0, "1"]), ("medal", [0, 2, True, 1.0, "1"]),
                              ("key", ["", "other", "IRON_CROSS"]), ("max_cost_raw", [COST - 1, -1, float(COST), True])):
            for value in values:
                with self.subTest(field=field, value=value):
                    self.reject(_state(), _decision(AWARD, **{field: value}))

    def test_sparse_native_indices_and_upper_bound(self):
        for index in (4096, 4097):
            state = _state()
            options = state["division_options"]["medal_options"]
            options["entries"][0]["entry"] = options["medals"][0]["medal"] = index
            dec = _decision(AWARD, entry=index, medal=index)
            if index == 4096:
                self.assertEqual(episode.validate_decision(state, dec), (AWARD, 0, 0))
            else:
                self.reject(state, dec)

    def test_eligibility_and_political_power_checked_in_fixed_point_units(self):
        for field, value in (("unit", OTHER), ("scale", 100), ("political_power_raw", COST - 1),
                             ("available", False), ("entries", []), ("medals", [])):
            state = _state()
            state["division_options"]["medal_options"][field] = value
            with self.subTest(field=field):
                self.reject(state, _decision(AWARD))
        for field, value in (("affordable", False), ("affordable", 1), ("cost_raw", -1), ("cost_raw", COST + 1)):
            state = _state()
            state["division_options"]["medal_options"]["medals"][0][field] = value
            with self.subTest(field=field, value=value):
                self.reject(state, _decision(AWARD))

    @contextmanager
    def _mock_runtime(self, write_receipt=None):
        state = _state()
        quote = state.pop("division_options")
        query_receipt = {"status": "completed", "code": "OK", "military": quote}
        with (tempfile.TemporaryDirectory(prefix="hoi4-division-tests-") as tmp,
              patch.object(player_session, "capture", side_effect=lambda *_: copy.deepcopy(state)),
              patch.object(player_session, "observe", side_effect=lambda _: copy.deepcopy(state["snapshot"])),
              patch.object(player_session, "act", side_effect=[query_receipt, write_receipt]) as send):
            runtime = mcp_server.Hoi4McpRuntime()
            runtime.memory = None
            runtime.session = player_session.PlayerSession(Path(tmp), 7, Path(tmp) / "session")
            yield runtime, send

    def test_single_command_returns_full_quote_in_both_receipt_modes(self):
        expected = _state()["division_options"]
        for mode in ("compact", "digest"):
            with self.subTest(mode=mode), self._mock_runtime() as (runtime, send):
                result = runtime.act_single(_decision(OPTIONS), return_mode=mode)
                self.assertEqual(result["cached_options"]["division_options"], expected)
                self.assertEqual(send.call_count, 1)

    def test_player_session_consumes_quote_and_never_resends_on_replay(self):
        for op in (RENAME, AWARD):
            with self.subTest(op=op), self._mock_runtime({"status": "completed", "code": "OK"}) as (runtime, send):
                session = runtime.session
                session.step({"turn": 1, "decision": _decision(OPTIONS)})
                self.assertEqual(session.state["division_options"], _state()["division_options"])
                session.step({"turn": 2, "decision": _decision(op)})
                self.assertEqual(send.call_args.kwargs["division_spec"], _decision(op)["division_spec"])
                self.assertEqual(send.call_args.kwargs["unit"], UNIT)
                self.assertNotIn("division_options", session.state)
                with self.assertRaises(ValueError):
                    session.step({"turn": 3, "decision": _decision(op)})
                self.assertEqual(send.call_count, 2)

    def test_unconfirmed_award_cannot_reuse_old_quote_after_resync(self):
        with self._mock_runtime(TimeoutError("lost receipt")) as (runtime, send):
            runtime.act_single(_decision(OPTIONS))
            with self.assertRaises(TimeoutError):
                runtime.act_single(_decision(AWARD))
            self.assertEqual(runtime.session.record["steps"][-1]["status"], "failed_no_resend")
            self.assertNotIn("division_options", runtime.session.state)
            with self.assertRaises(ValueError):
                runtime.act_single(_decision(AWARD))
            self.assertEqual(send.call_count, 2)


class DivisionWireTests(unittest.TestCase):
    """Exercise file serialization and response decoding with no game process."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="hoi4-division-wire-")
        self.addCleanup(tmp.cleanup)
        self.host = Path(tmp.name)
        self.reports = self.host / "reports"
        self.reports.mkdir()
        self.state = _state()
        self.snap = self.state["snapshot"]
        self.operations = []
        self.quote_mismatch = {}
        self.enterContext(patch.object(act, "observe", return_value=self.snap))
        self.enterContext(patch.object(act, "ticks", return_value=100))
        self.enterContext(patch.object(act, "exchange", side_effect=self.exchange))

    def exchange(self, host, pid, payload):
        wire = act.UNIT_REQUEST if len(payload) == 72 else act.REQUEST
        request = wire.unpack(payload)
        opcode, rid = request[3:5]
        op = next(name for name, number in act.op_registry.OPCODE_BY_NAME.items() if number == opcode)
        self.operations.append(op)
        if op != "military.observe":
            self.assertEqual(request[1:3], (2, 72))
            self.assertEqual(request[5:8], (1, 2, 3))
            self.assertEqual(request[9:], (0, 0, int(UNIT, 16)))
        if op in ("military.observe", OPTIONS):
            data = self.state["military"]
            if op == OPTIONS:
                data = dict(self.state["division_options"], quote_id=str(rid))
                del data["context"]
                data.update(self.quote_mismatch)
            (self.reports / f"military-{pid}-{rid:016x}.json").write_text(json.dumps(data), encoding="utf-8")
        else:
            self.assertIn(op, (RENAME, AWARD))
            spec = (self.reports / f"division-{pid}-{rid:016x}.spec").read_bytes()
            fields = (1, 1, COST) if op == AWARD else (0, 0, 0)
            expected = struct.pack("<QQQQQQIIq", rid, 1, 2, 3, int(UNIT, 16), self.quote_id, *fields)
            if op == RENAME:
                expected += _decision(op)["division_spec"]["name"].encode("utf-8")
            self.assertEqual(spec, expected)
        return {"code": "OK", "status": "completed", "request_id": str(rid),
                "receipt_path": str(self.reports / f"action-{pid}-{rid:016x}.response")}

    def test_quote_and_both_sidecars_preserve_full_request_identity(self):
        for op in (RENAME, AWARD):
            res = act.act(self.host, 7, OPTIONS, snapshot=self.snap, unit=UNIT)
            quote = res["military"]
            self.assertEqual(quote["context"], self.state["division_options"]["context"])
            self.assertEqual(quote["quote_id"], res["request_id"])
            self.quote_id = int(quote["quote_id"])
            spec = _decision(op, quote_id=quote["quote_id"])["division_spec"]
            act.act(self.host, 7, op, snapshot=self.snap, unit=UNIT, division_spec=spec)
            self.assertEqual(self.operations[-1], op)

    def test_replayed_quote_file_or_wrong_division_rejected(self):
        for override in ({"quote_id": "12345"}, {"unit": OTHER}):
            self.quote_mismatch = override
            with self.subTest(override=override), self.assertRaises(ValueError):
                act.act(self.host, 7, OPTIONS, snapshot=self.snap, unit=UNIT)

    def test_no_dispatch_without_native_method_or_own_unit(self):
        for field, value in (("division_commands", {}), ("units", [{"id": OTHER}])):
            self.state["military"] = _state()["military"]
            self.state["military"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                act.act(self.host, 7, OPTIONS, snapshot=self.snap, unit=UNIT)
            self.assertNotIn(OPTIONS, self.operations)

    def test_encoder_rejects_invalid_inputs_even_without_an_episode(self):
        from division_commands import encode_division_spec

        for op, bad in ((RENAME, {"name": "bad\nname"}), (AWARD, {"entry": 0}), (AWARD, {"medal": True}),
                        (AWARD, {"max_cost_raw": -1}), (RENAME, {"quote_id": "0"})):
            with self.subTest(op=op, bad=bad), self.assertRaises(ValueError):
                encode_division_spec(op, _decision(op, **bad)["division_spec"], 42, 1, 2, 3, int(UNIT, 16))
