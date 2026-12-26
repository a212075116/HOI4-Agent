"""Exercise the MCP route API offline, replacing only the game-side session."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))

import episode
import mcp_server
from test_player_session_batch import make_playable_state


FAST, SLOW = "0000000100000033", "0000000200000033"
ARMY = "000000aa00000001"
QUOTE, MOVE, ATTACK, CANCEL = ("military." + op for op in ("order_options", "move", "attack", "cancel"))


def _order(unit, target, attack=False):
    unit["destination"] = target
    unit["action"] = {"available": True, "code": 5 if attack else 4, "label": "attack" if attack else "move"}
    unit["cancel"]["legal"] = True
    unit["movement"] = {"available": True, "next_province": target,
                        "nominal_segment_hours": 2 if unit["id"] == FAST else 5}


def _stand(unit):
    unit["destination"] = 0
    unit["action"] = {"available": True, "code": 1, "label": "standing"}
    unit["cancel"]["legal"] = False
    unit["movement"] = {"available": False}


class _RouteSession:
    """Fast division captures 3 in four hours. The slow division reaches 2 in five."""

    def __init__(self):
        self.state = state = make_playable_state()
        self.record = {"actions": 0, "charged_hours": 0, "steps": [], "limits": {}}
        self.redirect = False
        self.after_step = None
        state["snapshot"]["capabilities"] = {
            "military": {"available": True, "full_unit_id_actions": True},
            "actions": {"available": True, "allowed": [QUOTE, MOVE, ATTACK, CANCEL, "time.wait", "time.advance"]},
        }
        state["events"].update(events=[], pending_count=0)
        state["politics"]["diplomacy"] = {"available": True, "targets": [{"country_id": 2, "at_war": True}]}
        state["map"] = {"available": True, "own_country_id": 1, "provinces": [
            {"id": p, "s": p, "o": 2 if p == 3 else 1, "c": 2 if p == 3 else 1,
             "e": [[q, 0] for q in (p - 1, p + 1) if 1 <= q <= 4]} for p in range(1, 5)
        ]}
        army = {"id": ARMY, "index": 1, "members": [FAST, SLOW], "member_count": 2, "orders_count": 1,
                "training": {"enabled": False, "until_trained": False},
                "battle_plan_tree": {"available": True, "orders": [
                    {"id": 1, "native_type": 2, "assigned_units": [FAST, SLOW], "execution_enabled": False}
                ]}}
        mil = state["military"]
        mil.update(available=True, country_id=1, war_context={"at_war": True},
                   armies={"available": True, "catalog_complete": True, "targets": [army]},
                   ordinary_orders={"available": True, "capability_catalog_version": 1, "supported_actions": [QUOTE]})
        mil["units"].append(copy.deepcopy(mil["units"][0]))
        for uid, u in zip((FAST, SLOW), mil["units"]):
            u.update(id=uid, province=1, exercise={"available": True, "army": {"id": ARMY, "enabled": False}})
            _stand(u)

    def unit(self, uid):
        return next(u for u in self.state["military"]["units"] if u["id"] == uid)

    def _advance(self, hours):
        self.record["charged_hours"] += hours
        date = self.state["snapshot"]["state"]["date"]
        date.update(raw=date["raw"] + hours, hour=date["hour"] + hours)
        for u in self.state["military"]["units"]:
            if u["destination"]:
                u["movement"]["nominal_segment_hours"] -= hours
                if u["movement"]["nominal_segment_hours"] <= 0:
                    u["province"] = u["destination"]
                    self.state["map"]["provinces"][u["province"] - 1]["c"] = 1
                    _stand(u)
                    if self.redirect and u["province"] == 2:
                        _order(u, 1)

    def step(self, payload):
        if payload["turn"] != self.record["actions"] + 1:
            raise AssertionError("Stale turn")
        for d in payload.get("batch") or [payload["decision"]]:
            op, hours, target = episode.validate_decision(self.state, d)
            snap = self.state["snapshot"]
            date = snap["state"]["date"]
            before = date["raw"]
            receipt = {"code": "OK", "status": "completed", "paused": True}
            if op in ("time.wait", "time.advance"):
                self._advance(hours)
            else:
                u = self.unit(d["unit"])
                if op == QUOTE:
                    options = [{"unit": u["id"], "from": u["province"], "target": row["id"],
                                "controller": row["c"], "owner": row["o"], "edge_kind": 0,
                                "relationship_known": True, "at_war_with_controller": row["c"] == 2,
                                "legal_move": row["c"] == 1, "legal_attack": row["c"] == 2}
                               for row in self.state["map"]["provinces"] if abs(row["id"] - u["province"]) == 1]
                    self.state["ordinary_order_options"] = receipt["military"] = {
                        "context": {k: snap[k] for k in ("session", "world", "action_revision")},
                        "available": True, "complete": True, "capability_catalog_version": 1,
                        "unit": u["id"], "from": u["province"], "options": options,
                    }
                elif op in (MOVE, ATTACK):
                    if u["destination"] or "ordinary_order_options" not in self.state:
                        raise AssertionError("Order replaced a running leg or skipped the unit quote")
                    _order(u, target, op == ATTACK)
                elif op == CANCEL and u["cancel"]["legal"]:
                    _stand(u)
                else:
                    raise AssertionError(d)
            if op != QUOTE:
                self.state.pop("ordinary_order_options", None)
                snap["action_revision"] += 1
            self.record["actions"] += 1
            step = {"decision": d, "receipt": receipt, "status": "observed",
                    "before_raw": before, "after_raw": date["raw"]}
            self.record["steps"].append(step)
            if self.after_step:
                return self.after_step(op, step)

    def orders(self, uid=FAST):
        return [(d["operation"], d["secondary"]) for step in self.record["steps"]
                if (d := step["decision"]).get("unit") == uid]


class LandRouteRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.runtime = mcp_server.Hoi4McpRuntime()
        self.runtime.session = self.session = _RouteSession()
        self.runtime.memory = None

    def route(self, dry_run=False, **params):
        return self.runtime.run_macro_tool(macro="tactical_strike_or_exploit", params=params, dry_run=dry_run)

    def test_only_selected_division_gets_fresh_orders_and_wait_stops_at_destination(self):
        args = dict(units=[FAST], waypoints=[2, 3, 4])
        self.assertTrue(self.route(dry_run=True, **args)["ok"])
        self.assertEqual(self.session.record["steps"], [])
        self.assertTrue(self.route(**args)["ok"])
        self.assertEqual(self.session.orders(), [(QUOTE, 0), (MOVE, 2)])
        self.assertEqual(self.session.record["charged_hours"], 0)
        self.runtime.act_single({"operation": "time.wait", "parameter": 12})
        self.assertEqual(self.session.orders(), [(QUOTE, 0), (MOVE, 2), (QUOTE, 0), (ATTACK, 3), (QUOTE, 0), (MOVE, 4)])
        self.assertEqual(self.session.orders(SLOW), [])
        self.assertEqual(self.session.unit(FAST)["province"], 4)
        self.assertEqual(self.session.record["charged_hours"], 6)

    def test_batch_and_advance_continue_each_division_at_its_own_speed(self):
        self.assertTrue(self.route(army_index=1, waypoints=[2, 3, 4])["ok"])
        self.runtime.act_batch([{"operation": "time.wait", "parameter": 4}])
        self.assertEqual(self.session.record["charged_hours"], 4)
        self.assertEqual(self.session.unit(FAST)["province"], 3)
        self.assertEqual(self.session.unit(SLOW)["province"], 1)
        self.runtime.act_single({"operation": "time.advance", "parameter": 1})
        self.assertEqual(self.session.record["charged_hours"], 5)
        self.assertEqual(self.session.orders(SLOW), [(QUOTE, 0), (MOVE, 2), (QUOTE, 0), (MOVE, 3)])

    def test_append_preserves_the_running_leg_and_queues_from_its_end(self):
        self.assertTrue(self.route(units=[FAST], waypoints=[2])["ok"])
        self.assertTrue(self.route(route_action="append", units=[FAST], waypoints=[3, 4])["ok"])
        self.assertEqual(self.session.orders(), [(QUOTE, 0), (MOVE, 2)])
        self.runtime.act_single({"operation": "time.wait", "parameter": 12})
        self.assertEqual(self.session.unit(FAST)["province"], 4)
        self.assertEqual(self.session.record["charged_hours"], 6)

    def test_status_and_cancel_preserve_the_current_leg_only(self):
        self.route(units=[FAST], waypoints=[2, 3])
        self.assertEqual(self.route(route_action="status")["routes"][FAST]["path"], [2, 3])
        self.assertTrue(self.route(route_action="cancel", units=[FAST])["ok"])
        self.runtime.act_single({"operation": "time.wait", "parameter": 6})
        self.assertEqual(self.session.orders(), [(QUOTE, 0), (MOVE, 2)])
        self.assertEqual(self.session.unit(FAST)["province"], 2)

    def test_plan_retask_preserved_by_default(self):
        self.session.redirect = True
        self.route(units=[FAST], waypoints=[2, 3])
        self.runtime.act_single({"operation": "time.wait", "parameter": 8})
        self.assertEqual(self.session.orders(), [(QUOTE, 0), (MOVE, 2)])
        self.assertEqual(self.session.unit(FAST)["destination"], 1)

    def test_opt_in_does_not_override_unassigned_unit(self):
        self.session.redirect = True
        army = self.session.state["military"]["armies"]["targets"][0]
        army["battle_plan_tree"]["orders"][0]["assigned_units"] = [SLOW]
        self.assertTrue(self.route(units=[FAST], waypoints=[2, 3], reclaim_on_arrival=True)["ok"])
        self.runtime.act_single({"operation": "time.wait", "parameter": 8})
        self.assertEqual(self.session.orders(), [(QUOTE, 0), (MOVE, 2)])

    def test_opt_in_does_not_override_a_retask_observed_before_wait(self):
        self.assertTrue(self.route(units=[FAST], waypoints=[2, 3], reclaim_on_arrival=True)["ok"])
        self.session.redirect = True
        self.session._advance(2)
        self.session.state["snapshot"]["action_revision"] += 1
        self.runtime.act_single({"operation": "time.wait", "parameter": 8})
        self.assertEqual(self.session.orders(), [(QUOTE, 0), (MOVE, 2)])

    def test_opt_in_reclaims_new_plan_order_on_arrival(self):
        self.session.redirect = True
        self.route(units=[FAST], waypoints=[2, 3], reclaim_on_arrival=True)
        self.runtime.act_single({"operation": "time.wait", "parameter": 8})
        self.assertEqual(self.session.orders(), [(QUOTE, 0), (MOVE, 2), (CANCEL, 0), (QUOTE, 0), (ATTACK, 3)])
        self.assertEqual(self.session.unit(FAST)["province"], 3)

    def test_append_cannot_authorize_attack_on_an_earlier_transit_tile(self):
        transit = self.session.state["map"]["provinces"][2]
        transit["c"] = 1
        self.assertTrue(self.route(units=[FAST], waypoints=[2, 4])["ok"])
        self.assertTrue(self.route(route_action="append", units=[FAST], waypoints=[3])["ok"])
        transit["c"] = 2  # Lost before we even reach 2. Only the return leg named 3.
        self.runtime.act_single({"operation": "time.wait", "parameter": 8})
        self.assertEqual(self.session.unit(FAST)["province"], 2)
        self.assertNotIn((ATTACK, 3), self.session.orders())

    def test_reject_mixed_or_invalid_arguments_before_dispatch(self):
        for extra in ({"army_index": 1}, {"units": [FAST, FAST]}, {"units": []}, {"target_province": 3},
                      {"units": ["not-an-id"]}, {"reclaim_on_arrival": 1}, {"min_org_pct": -1}):
            with self.subTest(extra=extra):
                self.assertFalse(self.route(**{"units": [FAST], "waypoints": [2, 3], **extra})["ok"])
        self.assertEqual(self.session.record["steps"], [])

    def test_low_organization_or_combat_blocks_the_next_leg(self):
        for field, key, value in (("readiness", "organization_ratio_raw", 29999), ("combat", "memberships", 1)):
            with self.subTest(field=field):
                self.assertTrue(self.route(units=[FAST], waypoints=[2, 3])["ok"])
                self.session.unit(FAST)[field][key] = value
                self.runtime.act_single({"operation": "time.wait", "parameter": 6})
                self.assertEqual(self.session.orders(), [(QUOTE, 0), (MOVE, 2)])
                self.assertLessEqual(self.session.record["charged_hours"], 2)
                self.runtime.session = self.session = _RouteSession()

    def test_neutral_target_never_becomes_an_attack(self):
        self.assertTrue(self.route(units=[FAST], waypoints=[2, 3])["ok"])
        self.session.state["map"]["provinces"][2]["c"] = 3
        self.runtime.act_single({"operation": "time.wait", "parameter": 8})
        self.assertEqual(self.session.orders(), [(QUOTE, 0), (MOVE, 2), (QUOTE, 0)])

    def test_stale_quote_rejected_without_order(self):
        def stale_quote(op, step):
            if op == QUOTE:
                step["receipt"]["military"]["context"]["action_revision"] -= 1

        self.session.after_step = stale_quote
        self.assertFalse(self.route(units=[FAST], waypoints=[2, 3])["ok"])
        self.assertEqual(self.session.orders(), [(QUOTE, 0)])

    def test_unconfirmed_attack_is_never_retried_or_followed_by_a_new_leg(self):
        def lost_receipt(op, step):
            if op == ATTACK:
                step.pop("receipt")
                step["status"] = "failed_no_resend"
                raise TimeoutError("Lost receipt after dispatch")

        self.assertTrue(self.route(units=[FAST], waypoints=[2, 3, 4])["ok"])
        self.session.after_step = lost_receipt
        self.runtime.act_single({"operation": "time.wait", "parameter": 8})
        self.session.after_step = None
        self.runtime.act_single({"operation": "time.wait", "parameter": 4})
        self.assertEqual(self.session.orders(), [(QUOTE, 0), (MOVE, 2), (QUOTE, 0), (ATTACK, 3)])
        self.assertEqual(self.session.unit(FAST)["province"], 3)

    def test_changed_world_cannot_inherit_orders_or_time(self):
        self.assertTrue(self.route(units=[FAST], waypoints=[2, 3])["ok"])
        self.session.state["snapshot"]["world"] = {"incarnation": 2}
        self.runtime.act_single({"operation": "time.wait", "parameter": 8})
        self.assertEqual(self.session.record["charged_hours"], 0)
        self.assertEqual(self.route(route_action="status")["routes"], {})

    def test_early_arrival_stops_following_batch_waits(self):
        self.assertTrue(self.route(units=[FAST], waypoints=[2, 3])["ok"])
        out = self.runtime.act_batch([{"operation": "time.wait", "parameter": 8},
                                      {"operation": "time.wait", "parameter": 5}])
        self.assertEqual(out["skipped_remaining"], 1)
        self.assertEqual(self.session.record["charged_hours"], 4)

    def test_move_only_also_applies_to_appended_waypoints(self):
        self.assertTrue(self.route(units=[FAST], waypoints=[2], mode="move")["ok"])
        self.assertTrue(self.route(route_action="append", units=[FAST], waypoints=[3])["ok"])
        self.runtime.act_single({"operation": "time.wait", "parameter": 6})
        self.assertEqual(self.session.orders(), [(QUOTE, 0), (MOVE, 2), (QUOTE, 0)])

    def test_wait_budget_validated_before_chunking(self):
        self.assertTrue(self.route(units=[FAST], waypoints=[2, 3])["ok"])
        self.session.record["limits"]["hours"] = 2
        with self.assertRaisesRegex(ValueError, "GAME_HOUR_BUDGET_EXCEEDED"):
            self.runtime.act_single({"operation": "time.wait", "parameter": 8})
        self.assertEqual(self.session.record["charged_hours"], 0)
        self.assertEqual(self.session.orders(), [(QUOTE, 0), (MOVE, 2)])

    def test_attention_interrupt_at_waypoint_precedes_dispatch(self):
        def interrupt(op, step):
            if op == "time.wait" and self.session.unit(FAST)["province"] == 2:
                step["receipt"]["code"] = "ATTENTION_REQUIRED"
                self.session.state["interruption"] = {"code": "ATTENTION_REQUIRED", "reason_mask": 1}
                return "ATTENTION_REQUIRED"

        self.assertTrue(self.route(units=[FAST], waypoints=[2, 3])["ok"])
        self.session.after_step = interrupt
        self.runtime.act_single({"operation": "time.wait", "parameter": 8})
        self.assertEqual(self.session.record["charged_hours"], 2)
        self.assertEqual(self.session.orders(), [(QUOTE, 0), (MOVE, 2)])
        self.session.after_step = None
        self.session.state.pop("interruption")  # Simulate servicing the interrupt.
        self.runtime.act_single({"operation": "time.wait", "parameter": 8})
        self.assertEqual(self.session.unit(FAST)["province"], 3)
