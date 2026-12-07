"""100% pure live-runtime unit tests for `aid_market_calculator.py` (zero disk scanning)."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import aid_market_calculator as amc  # noqa: E402

NONEXISTENT_GAME_ROOT = "/nonexistent/hoi4_dir/must_never_be_scanned"


def _make_chi_minor_state():
    """CHI at war with JAP: 5 MILs, 15 CIVs, -10,000 rifles, SOV via SIK overland, USA overseas w/ 0 convoys."""
    return {
        "snapshot": {
            "session": {"id": "1-0000000000000001"},
            "world": {"incarnation": 1},
            "state": {
                "date": {"raw": 100, "year": 1937, "month": 8, "day": 1, "hour": 1},
                "player_country": {"id": 10, "tag": "CHI"},
            },
            "capabilities": {
                "actions": {
                    "available": True,
                    "allowed": ["time.wait", "events.accept_popup", "military.train"],
                }
            },
        },
        "politics": {
            "diplomacy": {
                "available": True,
                "war_opponents": [{"country_id": 20, "tag": "JAP"}],
                "targets": [
                    {"country_id": 30, "tag": "SOV", "at_war": False},
                    {"country_id": 40, "tag": "USA", "at_war": False},
                    {"country_id": 50, "tag": "SIK", "at_war": False},
                ],
                "allies_in_war": [],
            }
        },
        "world_live": {
            "available": True,
            "countries": [
                {
                    "country_id": 10,
                    "tag": "CHI",
                    "name": "\x11YChina\x11!",
                    "ideology_group": "neutrality",
                    "at_war": True,
                    "war_enemy_tags": ["§RJAP§!"],
                },
                {
                    "country_id": 20,
                    "tag": "JAP",
                    "name": "Japan",
                    "ideology_group": "fascism",
                    "at_war": True,
                    "is_major": True,
                    "war_enemy_tags": ["CHI"],
                },
                {
                    "country_id": 30,
                    "tag": "SOV",
                    "name": "§RSoviet Union§!",
                    "ideology_group": "communism",
                    "at_war": True,
                    "is_major": True,
                    "war_enemy_tags": ["JAP"],
                },
                {
                    "country_id": 40,
                    "tag": "USA",
                    "name": "§BUnited States§!",
                    "ideology_group": "democratic",
                    "at_war": True,
                    "is_major": True,
                    "war_enemy_tags": ["JAP"],
                },
                {
                    "country_id": 50,
                    "tag": "SIK",
                    "name": "Sinkiang",
                    "ideology_group": "neutrality",
                    "at_war": False,
                },
            ],
        },
        "map": {
            "available": True,
            "own_country_id": 10,
            "own_tag": "CHI",
            "countries": {"10": "CHI", "20": "JAP", "30": "SOV", "40": "USA", "50": "SIK"},
            "provinces": [
                # CHI -> SIK -> SOV overland corridor
                {"id": 1001, "s": 613, "c": 10, "vp": 20, "e": [[1002, 0], [2001, 0]]},
                {"id": 1002, "s": 605, "c": 10, "vp": 10, "e": [[1001, 0], [5001, 0]]},
                {"id": 5001, "s": 617, "c": 50, "vp": 3, "e": [[1002, 0], [3001, 0]]},
                {"id": 3001, "s": 571, "c": 30, "vp": 15, "e": [[5001, 0], [3002, 0]]},
                {"id": 3002, "s": 219, "c": 30, "vp": 50, "e": [[3001, 0]]},
                # JAP enemy province
                {"id": 2001, "s": 609, "c": 20, "vp": 5, "e": [[1001, 0]]},
                # USA overseas (no land connection)
                {"id": 4001, "s": 361, "c": 40, "vp": 60, "coast": True, "port": True, "e": []},
            ],
        },
        "construction": {
            "civilian_factories": 15,
            "military_factories": 5,
            "available_civilian_factories": 10,
        },
        "production": {
            "military_factories": 5,
            "available_military_factories": 0,
            "lines": [
                {
                    "line": 0,
                    "equipment": "infantry_equipment_0",
                    "requested_factories": 5,
                    "active_factories": 5,
                    "efficiency": {"available": True, "ratio_scale": 100000, "ratio_raw": 50000},
                }
            ],
        },
        "inventory": {
            "available": True,
            "entries": [
                {"equipment": "convoy_1", "quantity": 0},
            ],
            "shortages": {
                "available": True,
                "fixed_scale": 100000,
                "entries": [
                    {
                        "archetype": "infantry_equipment",
                        "stockpile_raw": 0,
                        "need_raw": 1000000000,
                        "balance_raw": -1000000000,
                        "deficit_raw": 1000000000,  # -10,000 units
                        "daily_production_raw": 1750000,  # 17.5/day
                        "daily_balance_raw": 1750000,
                    },
                    {
                        "archetype": "convoy",
                        "stockpile_raw": 0,
                        "need_raw": 0,
                        "balance_raw": 0,
                        "deficit_raw": 0,
                    },
                ],
            },
        },
        "military": {
            "war_context": {"at_war": True, "opponents": [{"country_id": 20, "tag": "JAP"}]},
            "training": {
                "available": True,
                "free_manpower": 250000,
                "queued_manpower": 20000,
                "templates": [
                    {"index": 0, "name": "Juntuan", "required_manpower": 10000, "native_queue_condition": True},
                ],
            },
        },
        "events": {"available": True, "accept_popup_available": True, "popups": []},
    }


class AidMarketCalculatorTests(unittest.TestCase):
    def test_1_chi_minor_overland_sov_beats_convoy_blocked_usa_and_roi_verdict(self):
        st = _make_chi_minor_state()
        res = amc.calculate_aid_and_market_optimizer(st, game_root=NONEXISTENT_GAME_ROOT)

        self.assertTrue(res["available"])
        self.assertEqual(res["data_source"], "live_runtime_memory")
        self.assertEqual(res["player_tag"], "CHI")
        self.assertTrue(res["at_war"])

        donors = res["eligible_aid_donors"]["top_donors"]
        tags = [d["tag"] for d in donors]
        self.assertIn("SOV", tags)
        self.assertIn("USA", tags)
        sov = next(d for d in donors if d["tag"] == "SOV")
        usa = next(d for d in donors if d["tag"] == "USA")

        # SOV overland via SIK beats convoy-blocked USA
        self.assertLess(tags.index("SOV"), tags.index("USA"))
        self.assertEqual(sov["route_type"], "overland_zero_convoy")
        self.assertFalse(sov["convoy_bottleneck"])
        self.assertIn("shared_enemy", sov["reasons"])
        self.assertIn("overland_zero_convoy", sov["reasons"])
        self.assertGreaterEqual(sov["score"], 50.0)

        self.assertEqual(usa["route_type"], "overseas_needs_convoys")
        self.assertTrue(usa["convoy_bottleneck"])
        self.assertFalse(usa["valid_supply_route"])

        bvb = res["buy_vs_build_market_analysis"]
        self.assertEqual(bvb["overall_verdict"], "lend_lease_preferred_zero_civ")
        inf_item = next(it for it in bvb["items"] if it["archetype"] == "infantry_equipment")
        self.assertEqual(inf_item["deficit_units"], 10000.0)
        self.assertEqual(inf_item["deficit_ic"], 5000.0)
        self.assertEqual(inf_item["verdict"], "lend_lease_preferred_zero_civ")
        self.assertEqual(inf_item["market_vs_build_verdict"], "market_buy_strongly_favored")
        self.assertGreater(
            inf_item["self_produce"]["estimated_days_to_fill"],
            inf_item["international_market"]["estimated_market_delivery_days"],
        )

        guide = res["legal_deficit_signaling_guide"]
        self.assertTrue(guide["enabled"])
        self.assertGreater(guide["recommended_queue_divisions"], 0)
        self.assertIn("SOV", guide["high_score_valid_donors"])

    def test_2_incoming_lend_lease_popup_emits_ready_accept_action(self):
        st = _make_chi_minor_state()
        st["events"]["popups"] = [
            {
                "id": 701,
                "kind": "CLendLeaseAction",
                "title": "§RSoviet§! Lend-Lease Offer",
                "description": "1000 infantry equipment monthly",
                "sender_tag": "SOV",
                "sender_country_id": 30,
                "can_accept": True,
            },
            {
                "id": 702,
                "kind": "CSendExpeditionaryForceAction",
                "title": "Expeditionary Force",
                "sender_tag": "SOV",
                "can_accept": False,
            },
            {
                "id": 703,
                "kind": "diplomatic_offer",
                "title": "Non-Aggression Pact",
                "sender_tag": "SIK",
                "can_accept": True,
            },
        ]
        res = amc.calculate_aid_and_market_optimizer(st, game_root=NONEXISTENT_GAME_ROOT)

        pending = res["pending_incoming_aid"]
        self.assertEqual(pending["acceptable_aid_count"], 1)
        self.assertEqual(len(pending["popups"]), 1)
        self.assertEqual(pending["popups"][0]["id"], 701)
        self.assertEqual(pending["popups"][0]["aid_category"], "lend_lease")
        self.assertEqual(len(pending["other_acceptable_popups"]), 1)
        self.assertEqual(pending["other_acceptable_popups"][0]["id"], 703)

        self.assertEqual(len(res["ready_actions"]), 1)
        act = res["ready_actions"][0]
        self.assertEqual(act["operation"], "events.accept_popup")
        self.assertEqual(act["parameter"], 701)
        self.assertEqual(act["secondary"], 0)

    def test_3_industrial_major_ger_40mils_20day_deficit_self_produce_cheaper(self):
        st = {
            "snapshot": {
                "state": {"player_country": {"id": 1, "tag": "GER"}},
                "capabilities": {"actions": {"available": True, "allowed": ["time.wait"]}},
            },
            "world_live": {
                "available": True,
                "countries": [
                    {"country_id": 1, "tag": "GER", "ideology_group": "fascism", "is_major": True, "at_war": False},
                ],
            },
            "construction": {
                "civilian_factories": 35,
                "military_factories": 40,
                "available_civilian_factories": 25,
            },
            "production": {
                "military_factories": 40,
                "available_military_factories": 0,
                "lines": [
                    {
                        "line": 0,
                        "equipment": "infantry_equipment_1",
                        "requested_factories": 20,
                        "active_factories": 20,
                        "efficiency": {"available": True, "ratio_scale": 100000, "ratio_raw": 80000},
                    }
                ],
            },
            "inventory": {
                "available": True,
                "shortages": {
                    "available": True,
                    "fixed_scale": 100000,
                    "entries": [
                        {
                            "archetype": "infantry_equipment",
                            "stockpile_raw": 0,
                            "need_raw": 224000000,
                            "balance_raw": -224000000,
                            "deficit_raw": 224000000,  # 2,240 rifles
                            "daily_production_raw": 11200000,  # 112/day => 20.0 days
                            "daily_balance_raw": 11200000,
                        }
                    ],
                },
            },
        }
        res = amc.calculate_aid_and_market_optimizer(st, game_root=NONEXISTENT_GAME_ROOT)
        bvb = res["buy_vs_build_market_analysis"]
        self.assertEqual(bvb["overall_verdict"], "self_produce_cheaper")
        self.assertEqual(len(bvb["items"]), 1)
        item = bvb["items"][0]
        self.assertEqual(item["self_produce"]["estimated_days_to_fill"], 20.0)
        self.assertEqual(item["verdict"], "self_produce_cheaper")

    def test_4_native_action_support_honesty_and_zero_disk_io(self):
        st = _make_chi_minor_state()
        res_restricted = amc.calculate_aid_and_market_optimizer(st, game_root=NONEXISTENT_GAME_ROOT)
        nas = res_restricted["native_action_support"]

        self.assertIs(nas["accept_incoming_aid_popup"], True)
        self.assertIs(nas["queue_training_deficit_signal"], True)
        self.assertIs(nas["outbound_request_lend_lease"], False)
        self.assertIs(nas["outbound_international_market"], False)
        self.assertIs(nas["outbound_improve_relations"], False)
        self.assertIn("events.accept_popup", nas["details"]["outbound_request_lend_lease"]["reason"])
        self.assertIn("AAT", nas["details"]["outbound_international_market"]["reason"])

        # Dynamic check when diplomacy.improve_relations IS present in allowed actions
        st["snapshot"]["capabilities"]["actions"]["allowed"].append("diplomacy.improve_relations")
        res_allowed = amc.calculate_aid_and_market_optimizer(st, game_root=NONEXISTENT_GAME_ROOT)
        self.assertIs(res_allowed["native_action_support"]["outbound_improve_relations"], True)

    def test_5_market_params_zero_assigned_mil_and_enemy_blocked_corridor(self):
        # Minor at peace with 0 MILs on anti_air_equipment and 0 free MILs -> must build 7,200 IC MIL + 10% ramp
        st = _make_chi_minor_state()
        st["world_live"]["countries"][0]["at_war"] = False
        st["world_live"]["countries"][0]["war_enemy_tags"] = []
        st["politics"]["diplomacy"]["war_opponents"] = []
        st["military"]["war_context"] = {"at_war": False, "opponents": []}
        # Block corridor via enemy JAP sitting on province 5001 instead of SIK
        for prow in st["map"]["provinces"]:
            if prow["id"] == 5001:
                prow["c"] = 20  # JAP blocks overland
        st["inventory"]["shortages"]["entries"].append({
            "archetype": "anti_air_equipment",
            "stockpile_raw": 0,
            "need_raw": 40000000,
            "balance_raw": -40000000,
            "deficit_raw": 40000000,  # 400 AA guns * 4.0 IC = 1600 IC
            "daily_production_raw": 0,
            "daily_balance_raw": 0,
        })

        res = amc.calculate_aid_and_market_optimizer(
            st,
            params={
                "target_equipment": ["anti_air_equipment"],
                "market_civ_cap": 4,
                "market_price_markup": 0.85,
                "include_training_deficit_signal": False,
            },
            game_root=NONEXISTENT_GAME_ROOT,
        )
        self.assertFalse(res["legal_deficit_signaling_guide"]["enabled"])
        sov = next(d for d in res["eligible_aid_donors"]["top_donors"] if d["tag"] == "SOV")
        self.assertEqual(sov["route_type"], "overseas_needs_convoys")
        self.assertTrue(sov["convoy_bottleneck"])

        bvb = res["buy_vs_build_market_analysis"]
        self.assertEqual(bvb["overall_verdict"], "market_buy_strongly_favored")
        aa = bvb["items"][0]
        self.assertEqual(aa["archetype"], "anti_air_equipment")
        self.assertEqual(aa["self_produce"]["mode"], "build_7200ic_mil_then_10pct_ramp")
        self.assertEqual(aa["international_market"]["market_civ_cap"], 4)
        self.assertEqual(aa["international_market"]["market_ic_cost"], 1360.0)  # 1600 * 0.85
        self.assertEqual(aa["international_market"]["daily_civ_ic_delivery"], 16.0)  # 4 * 4.0
        self.assertEqual(aa["international_market"]["estimated_market_delivery_days"], 85.0)
        self.assertEqual(aa["international_market"]["civ_days_cost"], 340.0)

    def test_6_empty_state_safe_defaults(self):
        res = amc.calculate_aid_and_market_optimizer({}, game_root=NONEXISTENT_GAME_ROOT)
        self.assertTrue(res["available"])
        self.assertEqual(res["data_source"], "live_runtime_memory")
        self.assertEqual(res["ready_actions"], [])
        self.assertEqual(res["buy_vs_build_market_analysis"]["overall_verdict"], "no_active_deficits")

    def test_7_wave2_live_market_intel_and_dynamic_native_action_support(self):
        st = _make_chi_minor_state()
        st["politics"]["diplomacy"]["supported_actions"] = [
            "diplomacy.improve_relations",
            "diplomacy.request_market_access",
            "diplomacy.request_lend_lease",
            "market.observe",
            "market.purchase",
        ]
        st["market"] = {
            "available": True,
            "purchase_supported": True,
            "active_buyer_contracts": 1,
            "pending_buyer_requests": 0,
            "market_access_targets": [
                {"country_id": 40, "tag": "USA", "has_access": False, "can_request": True, "will_accept": True, "accept_score": 30},
            ],
            "offers": [
                {
                    "index": 2,
                    "seller_country_id": 30,
                    "seller_tag": "SOV",
                    "has_access": True,
                    "amount": 500,
                    "unit_ic": 0.50,
                    "price_level": 1,
                    "equipment_key": "infantry_equipment_1",
                    "equipment_name": "Infantry Equipment I",
                }
            ],
            "lend_lease_archetypes": [
                {"index": 1, "key": "infantry_equipment"},
            ],
            "lend_lease_targets": [
                {"country_id": 30, "tag": "SOV", "can_request": True, "will_accept": True, "accept_score": 45},
            ],
        }
        res = amc.calculate_aid_and_market_optimizer(st, params={"market_civ_cap": 3}, game_root=NONEXISTENT_GAME_ROOT)
        nas = res["native_action_support"]
        self.assertIs(nas["outbound_request_lend_lease"], True)
        self.assertIs(nas["outbound_international_market"], True)
        self.assertIs(nas["outbound_market_access"], True)
        self.assertIs(nas["outbound_improve_relations"], True)

        lmi = res["live_market_intel"]
        self.assertTrue(lmi["available"])
        self.assertEqual(lmi["offers_count"], 1)
        self.assertEqual(lmi["accessible_offers_count"], 1)
        self.assertEqual(lmi["matched_deficit_offers_count"], 1)
        self.assertEqual(lmi["willing_market_access_count"], 1)
        self.assertEqual(lmi["willing_lend_lease_count"], 1)

        ops = [a["operation"] for a in res["ready_actions"]]
        self.assertIn("market.purchase", ops)
        self.assertIn("diplomacy.request_market_access", ops)
        self.assertIn("diplomacy.request_lend_lease", ops)
        buy_act = next(a for a in res["ready_actions"] if a["operation"] == "market.purchase")
        self.assertEqual(buy_act["parameter"], 2)
        self.assertEqual(buy_act["civs"], 3)
        self.assertEqual(buy_act["amount"], 500)
        self.assertEqual(buy_act["secondary"], (3 << 24) | 500)
        ll_act = next(a for a in res["ready_actions"] if a["operation"] == "diplomacy.request_lend_lease")
        self.assertEqual((ll_act["parameter"], ll_act["secondary"]), (30, 1))


if __name__ == "__main__":
    unittest.main()
