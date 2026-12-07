"""Offline attention policy tests; not a native early-pause acceptance."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from attention_policy import AttentionPolicy
from attention_wait import wait_with_attention

A = "0000000100000033"
B = "0000000200000033"


def state():
    return dict(snapshot=dict(mode="singleplayer", session=dict(id="test"), world=dict(incarnation=1)),
                focus=dict(current=dict(focus=3)),
                research=dict(slot_count=1, slots=[dict(slot=0, technology_id=1)]),
                military=dict(readiness_ratio_scale=100000, units=[
                    dict(id=u, cancel=dict(available=True, combat_memberships=0),
                         readiness=dict(available=True, organization_ratio_raw=100000)) for u in (A, B)]))


def watch(unit=A, combat=True, threshold=30000):
    return dict(unit=unit, combat=combat, organization_below_raw=threshold)


class Tests(unittest.TestCase):
    def test_sampled_wait_stops_for_watched_not_other_unit(self):
        class Session:
            def __init__(self):
                self.state = state()
                self.state["snapshot"]["action_revision"] = 7
                self.record = dict(actions=0)
            def limit_reason(self): return None
            def step(self, message):
                self.record["actions"] += 1
                self.state["snapshot"]["action_revision"] += 1
                index = 1 if self.record["actions"] == 1 else 0
                self.state["military"]["units"][index]["cancel"]["combat_memberships"] = 1
                return None
        s = Session(); result = wait_with_attention(s, 13, [watch()])
        self.assertEqual(result["advanced_hours"], 2)
        self.assertEqual(result["reason"], "ATTENTION_REQUIRED")
        s = Session(); result = wait_with_attention(s, 13)
        self.assertEqual(result["advanced_hours"], 13)
        self.assertEqual(result["reason"], "WAIT_TARGET_REACHED")

    def test_sampled_wait_preflight_never_advances_when_unsupported(self):
        class Session:
            state = state()
        result = wait_with_attention(Session(), 13, required_events=True)
        self.assertEqual(result["advanced_hours"], 0)
        self.assertEqual(result["reason"], "ATTENTION_REQUIRED")

    def test_empty_list_never_checks_army(self):
        s = state(); del s["military"]
        self.assertFalse(AttentionPolicy(s).initial["should_stop"])

    def test_unwatched_unit_does_not_stop(self):
        s = state(); p = AttentionPolicy(s, [watch()])
        s["military"]["units"][1]["cancel"]["combat_memberships"] = 1
        s["military"]["units"][1]["readiness"]["organization_ratio_raw"] = 1
        self.assertFalse(p.update(s)["should_stop"])

    def test_watched_combat_and_dedup_and_rearm(self):
        s = state(); p = AttentionPolicy(s, [watch()])
        s["military"]["units"][0]["cancel"]["combat_memberships"] = 1
        r = p.update(s); self.assertEqual(r["raised"], [dict(code="WATCHED_UNIT_IN_COMBAT", unit=A)])
        self.assertTrue(p.update(s)["should_stop"]); self.assertEqual(p.update(s)["raised"], [])
        s["military"]["units"][0]["cancel"]["combat_memberships"] = 0
        p.update(s)
        s["military"]["units"][0]["cancel"]["combat_memberships"] = 1
        self.assertEqual(len(p.update(s)["raised"]), 1)

    def test_threshold_is_strict_and_scaled(self):
        s = state(); p = AttentionPolicy(s, [watch()])
        s["military"]["units"][0]["readiness"]["organization_ratio_raw"] = 30000
        self.assertFalse(p.update(s)["should_stop"])
        s["military"]["units"][0]["readiness"]["organization_ratio_raw"] = 29999
        self.assertEqual(p.update(s)["raised"][0]["code"], "WATCHED_ORGANIZATION_LOW")

    def test_initial_low_org_blocks_wait(self):
        s = state(); s["military"]["units"][0]["readiness"]["organization_ratio_raw"] = 1
        self.assertTrue(AttentionPolicy(s, [watch()]).initial["should_stop"])

    def test_disabled_checks(self):
        s = state(); s["military"]["units"][0]["cancel"]["combat_memberships"] = 2
        s["military"]["units"][0]["readiness"]["organization_ratio_raw"] = 0
        self.assertFalse(AttentionPolicy(s, [watch(combat=False, threshold=None)]).initial["should_stop"])

    def test_missing_unit_is_unknown_not_destroyed(self):
        s = state(); p = AttentionPolicy(s, [watch()]); s["military"]["units"] = []
        self.assertEqual(p.update(s)["raised"], [dict(code="WATCHED_UNIT_UNAVAILABLE", unit=A)])

    def test_unknown_organization_is_not_zero(self):
        s = state(); s["military"]["units"][0]["readiness"] = dict(available=False)
        self.assertEqual(AttentionPolicy(s, [watch(combat=False)]).initial["raised"][0]["code"], "WATCHED_ORGANIZATION_UNAVAILABLE")

    def test_world_change_rejects_and_original_identity_is_copied(self):
        s = state(); p = AttentionPolicy(s, [watch()]); s["snapshot"]["world"]["incarnation"] = 2
        with self.assertRaisesRegex(ValueError, "REARM_REQUIRED"): p.update(s)

    def test_global_research_ignores_army_list(self):
        s = state(); s["research"]["slots"][0]["technology_id"] = 0
        self.assertEqual(AttentionPolicy(s).initial["raised"], [dict(code="RESEARCH_IDLE", slot=0)])

    def test_focus_idle_not_claimed_completion(self):
        s = state(); s["focus"]["current"] = None
        self.assertEqual(AttentionPolicy(s).initial["raised"], [dict(code="FOCUS_IDLE")])

    def test_events_explicitly_unsupported(self):
        self.assertEqual(AttentionPolicy(state(), required_events=True).initial["raised"], [dict(code="REQUIRED_EVENTS_UNSUPPORTED")])

    def test_reject_invalid_configs(self):
        for cfg in ([watch(), watch()], [watch(unit="1")], [watch(threshold=True)],
                    [watch(threshold=100001)], [dict(unit=A)], [watch(combat=1)]):
            with self.subTest(cfg=cfg), self.assertRaises(ValueError): AttentionPolicy(state(), cfg)

    def test_missing_or_duplicate_observation_not_safe(self):
        for kind in ("focus", "research", "military"):
            s = state(); del s[kind]
            self.assertTrue(AttentionPolicy(s, [watch()]).initial["should_stop"])
        s = state(); s["military"]["units"].append(deepcopy(s["military"]["units"][0]))
        self.assertEqual(AttentionPolicy(s, [watch()]).initial["raised"][0]["code"], "WATCHED_UNIT_UNAVAILABLE")

    def test_input_not_modified(self):
        s = state(); before = deepcopy(s); AttentionPolicy(s, [watch()]); self.assertEqual(s, before)


if __name__ == "__main__":
    unittest.main()
