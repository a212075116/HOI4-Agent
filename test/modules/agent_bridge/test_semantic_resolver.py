"""Unit tests for tools/semantic_resolver.py (unittest + pytest compatible)."""

import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = ROOT / "tools"
TESTS_DIR = Path(__file__).resolve().parent
for p in (TOOLS_DIR, TESTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import semantic_resolver as sr  # noqa: E402


def _rich_state():
    return {
        "localization": {
            "entries": {
                "GER_rhineland": "Remilitarize the Rhineland",
                "GER_four_year_plan": "Four Year Plan",
                "GER_four_year_plan_alt": "Four Year Plan Variant",
                "electronic_mechanical_engineering": "Electronic Mechanical Engineering",
                "basic_machine_tools": "Basic Machine Tools",
                "STATE_64": "Brandenburg",
                "STATE_55": "Hessen",
                "industrial_complex": "Civilian Factory",
                "war_economy": "War Economy",
                "partial_economic_mobilisation": "Partial Mobilisation",
                "free_trade": "Free Trade",
                "ger_mefo_bills": "MEFO Bills",
                "ger_army_chief_offensive": "Offensive Doctrine Chief",
                "POL": "Poland",
                "ETH": "Ethiopia",
                "ROM": "Romania",
                "SOV": "Soviet Union",
            }
        },
        "focus": {
            "candidates": [
                {"focus": 10, "name": "GER_rhineland", "selectable_now": True},
                {"focus": 11, "name": "GER_four_year_plan", "selectable_now": True},
                {"focus": 12, "name": "GER_four_year_plan_alt", "selectable_now": False},
                {"focus": 13, "name": "GER_army_innovations", "selectable_now": True},
                {"focus": 14, "name": "GER_naval_rearmament", "selectable_now": False},
                {"focus": 15, "name": "GER_air_innovations", "selectable_now": True},
            ]
        },
        "research": {
            "candidates": [
                {"id": 101, "name": "electronic_mechanical_engineering", "native_start_check_passed": True},
                {"id": 102, "name": "basic_machine_tools", "native_start_check_passed": True},
                {"id": 103, "name": "basic_machine_tools_2", "native_start_check_passed": False},
            ]
        },
        "construction": {
            "civilian_type": 1,
            "military_type": 2,
            "building_types": {
                "industrial_complex": 1,
                "arms_factory": 2,
                "infrastructure": 3,
                "dockyard": 4,
                "air_base": 5,
                "anti_air_building": 6,
                "radar_station": 7,
                "synthetic_refinery": 8,
                "fuel_silo": 9,
                "rocket_site": 10,
                "nuclear_reactor": 11,
            },
            "locations": [
                {"id": 64, "decision_info": {"state_name": "Brandenburg"}, "can_queue_civilian": True},
                {"id": 55, "name": "Hessen", "can_queue_military": True},
                {"id": 50, "can_queue_civilian": True},
            ],
        },
        "production": {
            "equipment_choices": [
                {"equipment": 0, "equipment_key": "convoy_1", "name": "Convoy", "military_line_supported": False},
                {"equipment": 1, "equipment_key": "infantry_equipment_1", "name": "Infantry Equipment I", "military_line_supported": True},
                {"equipment": 2, "equipment_key": "artillery_equipment_1", "equipment_name": "Artillery I", "military_line_supported": True},
                {"equipment": 3, "name": "infantry_equipment_0", "military_line_supported": False},
                {"equipment": 4, "name": "infantry_equipment_0", "military_line_supported": True},
            ],
            "lines": [
                {"line": 0, "equipment": "infantry_equipment_1", "equipment_name": "Infantry Equipment I"},
                {"line": 1, "equipment": "artillery_equipment_1", "name": "Artillery I"},
                {"line": 2, "equipment": "support_equipment_1"},
            ],
        },
        "politics": {
            "laws": [
                {"id": 21, "name": "civilian_economy", "can_select": False, "installed": True},
                {"id": 22, "name": "war_economy", "can_select": True, "installed": False},
                {"id": 23, "name": "war_economy_blocked", "title": "War Economy", "can_select": False, "installed": False},
                {"id": 24, "name": "free_trade", "can_select": True, "installed": False},
            ],
            "advisors": {
                "candidates": [
                    {"id": 31, "key": "hjalmar_schacht", "name": "Hjalmar Schacht", "can_appoint": True, "installed": False},
                    {"id": 32, "key": "hjalmar_schacht_locked", "name": "Hjalmar Schacht", "can_appoint": False, "installed": False},
                    {"id": 33, "key": "walther_funk", "name": "Walther Funk", "can_appoint": True, "installed": False},
                ]
            },
            "ideas": [
                {"id": 41, "key": "ger_mefo_bills", "can_select": False, "installed": True, "group": "economy"},
                {"id": 42, "key": "krupp", "title": "Krupp", "can_select": True, "installed": False, "group": "industrial"},
                {"id": 43, "key": "ig_farben", "title": "IG Farben", "can_select": True, "installed": False, "group": "industrial"},
            ],
            "decisions": {
                "decisions": [
                    {"id": 51, "key": "ger_army_chief_offensive", "can_select": True},
                    {"id": 52, "key": "war_bonds", "title": "War Bonds", "can_select": False},
                    {"id": 53, "key": "war_bonds_active", "title": "War Bonds", "can_select": True},
                ]
            },
            "diplomacy": {
                "targets": [
                    {"country_id": 2, "tag": "POL", "at_war": False},
                    {"country_id": 3, "tag": "ETH", "at_war": True},
                    {"country_id": 4, "tag": "ROM", "at_war": False},
                ],
                "callable_allies": [
                    {"ally_country_id": 4, "ally_tag": "ROM", "enemy_country_id": 3, "enemy_tag": "ETH"}
                ],
            },
        },
        "war_justification_options": {
            "options": [
                {"state_id": 85, "state_name": "Danzig", "can_start": True},
                {"state_id": 88, "state_name": "Krakow", "can_start": True},
            ]
        },
        "military": {
            "training": {
                "templates": [
                    {"index": 0, "name": "Infanterie-Division", "native_queue_condition": True},
                    {"index": 1, "name": "Panzer-Division", "native_queue_condition": True},
                ]
            }
        },
        "map": {
            "countries": {"2": "POL", "3": "ETH", "5": "SOV"},
            "states": {"763": "Konigsberg", "5": "Ostpreussen"},
        },
    }


class SemanticResolverTests(unittest.TestCase):
    def test_already_int_inputs_noop_and_non_mutation(self):
        st = _rich_state()
        raw = {"operation": "focus.select", "parameter": 10, "secondary": 0, "reason": "test"}
        raw_copy = copy.deepcopy(raw)
        res, aliases = sr.resolve_decision_aliases(st, raw)
        self.assertEqual(raw, raw_copy)
        self.assertIsNot(res, raw)
        self.assertEqual(res["parameter"], 10)
        self.assertEqual(aliases, [])

    def test_time_wait_and_advance_days_and_strings(self):
        st = _rich_state()
        raw = {"operation": "time.wait", "days": 7, "reason": "wait 1w"}
        res, aliases = sr.resolve_decision_aliases(st, raw)
        self.assertIn("days", raw)
        self.assertNotIn("days", res)
        self.assertEqual(res["parameter"], 168)
        self.assertEqual(aliases, [{"field": "days", "input": 7, "resolved_id": 168, "label": "168h"}])

        res_float, _ = sr.resolve_decision_aliases(st, {"operation": "time.advance", "days": 1.5})
        self.assertEqual(res_float["parameter"], 36)

        for inp, exp in (("7d", 168), ("14d", 336), ("30d", 720), ("1.5d", 36), ("48h", 48), ("168", 168)):
            out, al = sr.resolve_decision_aliases(st, {"operation": "time.wait", "parameter": inp})
            self.assertEqual(out["parameter"], exp)
            self.assertEqual(al[0]["resolved_id"], exp)

        with self.assertRaisesRegex(ValueError, "CONFLICTING_DAYS_AND_PARAMETER"):
            sr.resolve_decision_aliases(st, {"operation": "time.wait", "days": 2, "parameter": 24})

        with self.assertRaisesRegex(ValueError, r"^SEMANTIC_RESOLVE_NOT_FOUND:time\.wait:parameter:bogus:candidates="):
            sr.resolve_decision_aliases(st, {"operation": "time.wait", "parameter": "bogus"})

    def test_focus_select_and_helper_removal_and_matching_precedence(self):
        st = _rich_state()
        raw = {"operation": "focus.select", "focus_key": "GER_rhineland"}
        res, aliases = sr.resolve_decision_aliases(st, raw)
        self.assertIn("focus_key", raw)
        self.assertNotIn("focus_key", res)
        self.assertEqual(res["parameter"], 10)
        self.assertEqual(aliases[0]["field"], "focus_key")

        res_key, _ = sr.resolve_decision_aliases(st, {"operation": "focus.select", "key": "ger_four_year_plan"})
        self.assertEqual(res_key["parameter"], 11)

        res_loc, _ = sr.resolve_decision_aliases(st, {"operation": "focus.select", "parameter": "remilitarize the rhineland"})
        self.assertEqual(res_loc["parameter"], 10)

        # Exact title match beats substring match ("Four Year Plan" vs "Four Year Plan Variant")
        res_exact_title, _ = sr.resolve_decision_aliases(st, {"operation": "focus.select", "parameter": "four year plan"})
        self.assertEqual(res_exact_title["parameter"], 11)

        # Ambiguous across multiple same-tier matches
        with self.assertRaisesRegex(ValueError, r"^SEMANTIC_RESOLVE_AMBIGUOUS:focus\.select:parameter:innovations:matches="):
            sr.resolve_decision_aliases(st, {"operation": "focus.select", "parameter": "innovations"})

        # Not found includes <= 5 real candidates
        with self.assertRaises(ValueError) as ctx:
            sr.resolve_decision_aliases(st, {"operation": "focus.select", "parameter": "missing_focus"})
        msg = str(ctx.exception)
        self.assertTrue(msg.startswith("SEMANTIC_RESOLVE_NOT_FOUND:focus.select:parameter:missing_focus:candidates="))
        self.assertIn("GER_rhineland", msg)

    def test_research_and_construction_aliases(self):
        st = _rich_state()
        res_r, _ = sr.resolve_decision_aliases(st, {"operation": "research.start", "parameter": 0, "secondary": "Electronic Mechanical Engineering"})
        self.assertEqual(res_r["secondary"], 101)

        res_rr, _ = sr.resolve_decision_aliases(st, {"operation": "research.replace", "parameter": 0, "secondary": "BASIC_MACHINE_TOOLS"})
        self.assertEqual(res_rr["secondary"], 102)

        for alias, expected_tok in (
            ("civ", 1), ("civilian", 1), ("industrial_complex", 1),
            ("mil", 2), ("military", 2), ("arms_factory", 2),
            ("infra", 3), ("infrastructure", 3),
            ("dockyard", 4), ("airbase", 5), ("air_base", 5),
            ("aa", 6), ("anti_air", 6), ("anti_air_building", 6),
            ("radar", 7), ("radar_station", 7),
            ("refinery", 8), ("synthetic_refinery", 8),
            ("silo", 9), ("fuel_silo", 9),
            ("rocket", 10), ("rocket_site", 10),
            ("nuclear", 11), ("nuclear_reactor", 11),
        ):
            out, _ = sr.resolve_decision_aliases(st, {"operation": "construction.queue", "parameter": "Brandenburg", "secondary": alias})
            self.assertEqual(out["parameter"], 64)
            self.assertEqual(out["secondary"], expected_tok)

        out_loc, _ = sr.resolve_decision_aliases(st, {"operation": "construction.queue", "parameter": "STATE_50", "secondary": "Civilian Factory"})
        self.assertEqual(out_loc["parameter"], 50)
        self.assertEqual(out_loc["secondary"], 1)

        # Missing live building type must fail strictly against live state
        st_no_nuke = copy.deepcopy(st)
        del st_no_nuke["construction"]["building_types"]["nuclear_reactor"]
        with self.assertRaisesRegex(ValueError, r"^SEMANTIC_RESOLVE_NOT_FOUND:construction\.queue:secondary:nuclear:candidates="):
            sr.resolve_decision_aliases(st_no_nuke, {"operation": "construction.queue", "parameter": 64, "secondary": "nuclear"})

    def test_production_politics_decisions_and_training(self):
        st = _rich_state()
        # production.create prefers mil_supported=True when name matches multiple
        p_create, _ = sr.resolve_decision_aliases(st, {"operation": "production.create", "parameter": "infantry_equipment_0"})
        self.assertEqual(p_create["parameter"], 4)
        p_create2, _ = sr.resolve_decision_aliases(st, {"operation": "production.create", "parameter": "Artillery I"})
        self.assertEqual(p_create2["parameter"], 2)

        # production.assign
        p_asg, _ = sr.resolve_decision_aliases(st, {"operation": "production.assign", "parameter": "support_equipment_1", "secondary": 3})
        self.assertEqual(p_asg["parameter"], 2)

        # politics.law & select_law (can_select=True preferred)
        law_r, _ = sr.resolve_decision_aliases(st, {"operation": "politics.select_law", "parameter": "War Economy"})
        self.assertEqual(law_r["parameter"], 22)
        law_r2, _ = sr.resolve_decision_aliases(st, {"operation": "politics.law", "parameter": "free_trade"})
        self.assertEqual(law_r2["parameter"], 24)

        # politics.advisor & appoint_advisor (can_appoint=True preferred)
        adv_r, _ = sr.resolve_decision_aliases(st, {"operation": "politics.appoint_advisor", "parameter": "Hjalmar Schacht"})
        self.assertEqual(adv_r["parameter"], 31)
        adv_r2, _ = sr.resolve_decision_aliases(st, {"operation": "politics.advisor", "parameter": "walther_funk"})
        self.assertEqual(adv_r2["parameter"], 33)

        # politics.idea & replace_idea
        idea_r, _ = sr.resolve_decision_aliases(st, {"operation": "politics.select_idea", "parameter": "krupp"})
        self.assertEqual(idea_r["parameter"], 42)
        idea_rep, _ = sr.resolve_decision_aliases(st, {"operation": "politics.replace_idea", "parameter": "MEFO Bills", "secondary": "IG Farben"})
        self.assertEqual(idea_rep["parameter"], 41)
        self.assertEqual(idea_rep["secondary"], 43)

        # decisions.describe / decisions.select (can_select=True preferred)
        dec_r, _ = sr.resolve_decision_aliases(st, {"operation": "decisions.describe", "parameter": "Offensive Doctrine Chief"})
        self.assertEqual(dec_r["parameter"], 51)
        dec_r2, _ = sr.resolve_decision_aliases(st, {"operation": "decisions.select", "parameter": "War Bonds"})
        self.assertEqual(dec_r2["parameter"], 53)

        # military.train
        trn_r, _ = sr.resolve_decision_aliases(st, {"operation": "military.train", "parameter": "Panzer-Division", "secondary": 6521})
        self.assertEqual(trn_r["parameter"], 1)

    def test_diplomacy_and_area_defense(self):
        st = _rich_state()
        for op in (
            "diplomacy.declaration_options",
            "diplomacy.declare_war",
            "diplomacy.justification_options",
            "diplomacy.cancel_justification",
            "diplomacy.improve_relations",
            "diplomacy.stop_improving",
            "diplomacy.request_military_access",
        ):
            r, _ = sr.resolve_decision_aliases(st, {"operation": op, "parameter": "POL"})
            self.assertEqual(r["parameter"], 2)

        # Country localized name via map.countries + localization
        r_sov, _ = sr.resolve_decision_aliases(st, {"operation": "diplomacy.declaration_options", "parameter": "Soviet Union"})
        self.assertEqual(r_sov["parameter"], 5)

        # diplomacy.call_ally (both ally and enemy)
        r_ally, al = sr.resolve_decision_aliases(st, {"operation": "diplomacy.call_ally", "parameter": "Romania", "secondary": "ETH"})
        self.assertEqual(r_ally["parameter"], 4)
        self.assertEqual(r_ally["secondary"], 3)
        self.assertEqual(len(al), 2)

        # diplomacy.justify_state (country tag + cached state name)
        r_just, _ = sr.resolve_decision_aliases(st, {"operation": "diplomacy.justify_state", "parameter": "POL", "secondary": "Danzig"})
        self.assertEqual(r_just["parameter"], 2)
        self.assertEqual(r_just["secondary"], 85)

        # military.area_defense_create presets + mixed states list without mutating input list
        for preset, mask in (("ports_vp", 6), ("ports_coast_vp", 70), ("ports", 4), ("vp", 2), ("coast", 64), ("all", 70)):
            orig_states = [64, "Konigsberg", "Hessen"]
            raw = {"operation": "military.area_defense_create", "parameter": 1, "secondary": preset, "states": orig_states}
            r_ad, _ = sr.resolve_decision_aliases(st, raw)
            self.assertEqual(r_ad["secondary"], mask)
            self.assertEqual(r_ad["states"], [64, 763, 55])
            self.assertEqual(orig_states, [64, "Konigsberg", "Hessen"])

    def test_wave2_diplomacy_and_market_aliases(self):
        st = _rich_state()
        st["market"] = {
            "available": True,
            "lend_lease_archetypes": [
                {"index": 1, "key": "infantry_equipment"},
                {"index": 2, "key": "artillery_equipment"},
            ],
        }
        # Country tags + mode flags for send_attache & request_market_access
        r_att, _ = sr.resolve_decision_aliases(st, {"operation": "diplomacy.send_attache", "parameter": "POL", "secondary": "send"})
        self.assertEqual((r_att["parameter"], r_att["secondary"]), (2, 0))
        r_att_rec, _ = sr.resolve_decision_aliases(st, {"operation": "diplomacy.send_attache", "parameter": "ROM", "secondary": "recall"})
        self.assertEqual((r_att_rec["parameter"], r_att_rec["secondary"]), (4, 1))

        r_ma, _ = sr.resolve_decision_aliases(st, {"operation": "diplomacy.request_market_access", "parameter": "POL", "secondary": "request"})
        self.assertEqual((r_ma["parameter"], r_ma["secondary"]), (2, 0))
        r_ma_rev, _ = sr.resolve_decision_aliases(st, {"operation": "diplomacy.request_market_access", "parameter": "POL", "secondary": "revoke"})
        self.assertEqual((r_ma_rev["parameter"], r_ma_rev["secondary"]), (2, 1))

        # request_lend_lease: country tag + "fuel" -> 0 or archetype key -> index
        r_ll_fuel, _ = sr.resolve_decision_aliases(st, {"operation": "diplomacy.request_lend_lease", "parameter": "ROM", "secondary": "fuel"})
        self.assertEqual((r_ll_fuel["parameter"], r_ll_fuel["secondary"]), (4, 0))
        r_ll_inf, al_ll = sr.resolve_decision_aliases(st, {"operation": "diplomacy.request_lend_lease", "parameter": "ROM", "secondary": "infantry_equipment"})
        self.assertEqual((r_ll_inf["parameter"], r_ll_inf["secondary"]), (4, 1))
        self.assertEqual(len(al_ll), 2)

        # market.purchase: civs + amount packing & stripping without mutating raw input
        raw_buy = {"operation": "market.purchase", "parameter": 3, "civs": 5, "amount": 250}
        raw_buy_copy = copy.deepcopy(raw_buy)
        r_buy, al_buy = sr.resolve_decision_aliases(st, raw_buy)
        self.assertEqual(raw_buy, raw_buy_copy)
        self.assertNotIn("civs", r_buy)
        self.assertNotIn("amount", r_buy)
        self.assertEqual(r_buy["parameter"], 3)
        self.assertEqual(r_buy["secondary"], (5 << 24) | 250)
        self.assertEqual(al_buy[0]["resolved_id"], (5 << 24) | 250)

        with self.assertRaisesRegex(ValueError, "MARKET_PURCHASE_INVALID_CIVS"):
            sr.resolve_decision_aliases(st, {"operation": "market.purchase", "parameter": 1, "civs": 16})
        with self.assertRaisesRegex(ValueError, "MARKET_PURCHASE_INVALID_AMOUNT"):
            sr.resolve_decision_aliases(st, {"operation": "market.purchase", "parameter": 1, "amount": 0})
        with self.assertRaisesRegex(ValueError, "CONFLICTING_MARKET_PURCHASE_SECONDARY_AND_HELPERS"):
            sr.resolve_decision_aliases(st, {"operation": "market.purchase", "parameter": 1, "secondary": 100, "civs": 2})

    def test_round3_peace_and_leader_name_aliases(self):
        st = _rich_state()
        st["localization"]["entries"].update({
            "SHX": "Shanxi",
            "STATE_615": "Shanxi",
            "STATE_621": "Suiyuan",
        })
        st["politics"]["diplomacy"]["targets"].append({"country_id": 82, "tag": "SHX", "name": "Shanxi"})
        st["politics"]["peace"] = {
            "available": True,
            "pending": True,
            "complete": True,
            "can_act": True,
            "score_available": 500,
            "options": [
                {"type": "take_state", "target_country": 82, "state_id": 615, "price": 100, "selectable": True, "already_selected": False},
                {"type": "take_state", "target_country": 82, "state_id": 621, "price": 80, "selectable": True, "already_selected": False},
            ],
        }
        # 1) Tag + state name
        r1, al1 = sr.resolve_decision_aliases(st, {"operation": "peace.select_take_state", "parameter": "SHX", "secondary": "Suiyuan"})
        self.assertEqual((r1["parameter"], r1["secondary"]), (82, 621))
        self.assertEqual(len(al1), 2)
        # 2) Omitted / 0 target_country auto-inferred from unique state_id
        r2, al2 = sr.resolve_decision_aliases(st, {"operation": "peace.select_take_state", "parameter": 0, "secondary": 615})
        self.assertEqual((r2["parameter"], r2["secondary"]), (82, 615))
        self.assertTrue(any("auto_target_country" in a["label"] for a in al2))
        # 3) Swapped (state_id, target_country) auto-repaired
        r3, al3 = sr.resolve_decision_aliases(st, {"operation": "peace.select_take_state", "parameter": 615, "secondary": 82})
        self.assertEqual((r3["parameter"], r3["secondary"]), (82, 615))
        self.assertTrue(any(a["label"] == "swapped_state_and_target_country" for a in al3))
        # 4) (state_id, 0) auto-repaired when unique loser
        r4, _ = sr.resolve_decision_aliases(st, {"operation": "peace.select_take_state", "parameter": 621, "secondary": 0})
        self.assertEqual((r4["parameter"], r4["secondary"]), (82, 621))

        # 5) Leader names on army_leader_assign and army_group_leader_assign
        st["military"]["commanders"] = {
            "available": True,
            "targets": [
                {"index": 1, "leader": {"id": "L1", "name": "Fu Zuoyi", "rank_code": 1, "assigned": False}},
                {"index": 2, "leader": {"id": "L2", "name": "Chiang Kai-shek", "rank_code": 2, "assigned": False}},
            ],
        }
        st["army_leader_options"] = {
            "available": True,
            "army_index": 1,
            "options": [
                {"index": 4, "eligible": True, "leader": {"id": "L1", "name": "Fu Zuoyi"}},
            ],
        }
        r_ldr, al_ldr = sr.resolve_decision_aliases(st, {"operation": "military.army_leader_assign", "parameter": 1, "secondary": "Fu Zuoyi"})
        self.assertEqual((r_ldr["parameter"], r_ldr["secondary"]), (1, 4))
        self.assertEqual(al_ldr[0]["resolved_id"], 4)
        r_fm, _ = sr.resolve_decision_aliases(st, {"operation": "military.army_group_leader_assign", "parameter": 1, "secondary": "Chiang Kai-shek"})
        self.assertEqual((r_fm["parameter"], r_fm["secondary"]), (1, 2))


if __name__ == "__main__":
    unittest.main()
