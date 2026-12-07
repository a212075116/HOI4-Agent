"""Regression tests for Paradox escape cleaning across state_digest, map_and_tree_intel, and world_intel."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))

import briefing  # noqa: E402
import map_and_tree_intel as mti  # noqa: E402
import state_digest as sd  # noqa: E402
import world_intel as wi  # noqa: E402


class ParadoxLocCleaningTests(unittest.TestCase):
    def test_clean_text_and_clean_loc_cover_all_escape_variants(self):
        cases = [
            (
                "\x11YMilitary Factory\x11! construction speed: 0.10000",
                "Military Factory construction speed: 0.10000",
            ),
            (
                "\x11YMilitary Factory \x11!  construction speed: 0.10000",
                "Military Factory construction speed: 0.10000",
            ),
            (
                "§YWarning§! §R-15.0%§! §G+10.0%§! §HInfo§! §0Zero§9Nine",
                "Warning -15.0% +10.0% Info ZeroNine",
            ),
            (
                "\x11RWe are losing!\x11!",
                "We are losing!",
            ),
            (
                "§Y§RNested \x11GColor\x11!\x11!§!§!  Code",
                "Nested Color Code",
            ),
            (
                "  §Y军用工厂§! 建造速度：\x11G+10.0%\x11! / §R-5.5%§!（1936年，±0.5；OK!）\\n\t下一行  ",
                "军用工厂 建造速度：+10.0% / -5.5%（1936年，±0.5；OK!） 下一行",
            ),
            (
                "\x12GER\x11YPolish Germany\x11! was puppeted.\n",
                "Polish Germany was puppeted.",
            ),
            (
                "Section § 5 stays intact; trailing\x11",
                "Section § 5 stays intact; trailing",
            ),
            (
                "\x11Y\x11!§G§!",
                "",
            ),
        ]
        for raw, expected in cases:
            self.assertEqual(sd.clean_text(raw), expected, f"clean_text failed for {raw!r}")
            self.assertEqual(mti._clean_loc(raw), expected, f"_clean_loc failed for {raw!r}")

        self.assertIsNone(sd.clean_text(None))
        self.assertEqual(sd.clean_text(42), 42)
        self.assertEqual(mti._clean_loc(None), "")
        self.assertEqual(mti._clean_loc('Quoted \\"Title\\"'), 'Quoted "Title"')

    def test_world_opening_json_and_md_end_to_end_real_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            groot = troot / "fake_hoi4"
            (groot / "history" / "countries").mkdir(parents=True)
            (groot / "history" / "states").mkdir(parents=True)
            (groot / "history" / "units").mkdir(parents=True)
            (groot / "localisation" / "english").mkdir(parents=True)
            (groot / "localisation" / "simp_chinese").mkdir(parents=True)

            (groot / "localisation" / "english" / "countries_l_english.yml").write_text(
                'l_english:\n GER:0 "§YGerman Reich§!"\n ENG:0 "§BUnited Kingdom§!"\n',
                encoding="utf-8-sig",
            )
            (groot / "localisation" / "simp_chinese" / "countries_l_simp_chinese.yml").write_text(
                'l_simp_chinese:\n GER:0 "\x11Y德意志国\x11!"\n',
                encoding="utf-8-sig",
            )
            (groot / "history" / "states" / "64-Brandenburg.txt").write_text(
                "state = { id = 64 history = { owner = GER industrial_complex = 10 arms_factory = 10 } }\n",
                encoding="utf-8",
            )
            (groot / "history" / "states" / "126-London.txt").write_text(
                "state = { id = 126 history = { owner = ENG industrial_complex = 20 arms_factory = 20 } }\n",
                encoding="utf-8",
            )
            (groot / "history" / "countries" / "GER - Germany.txt").write_text(
                "set_research_slots = 4\nruling_party = fascism\n",
                encoding="utf-8",
            )
            (groot / "history" / "countries" / "ENG - Britain.txt").write_text(
                "set_research_slots = 4\nruling_party = democratic\ncreate_faction = Allies\n",
                encoding="utf-8",
            )

            state = {
                "snapshot": {
                    "session": {"id": "s-loc"},
                    "world": {"incarnation": 1},
                    "state": {
                        "date": {"raw": 1, "year": 1936, "month": 1, "day": 1, "hour": 0},
                        "player_country": {"id": 1, "tag": "GER"},
                    },
                    "capabilities": {"actions": {"available": True, "allowed": ["time.wait"]}},
                },
                "research": {"country": {"id": 1, "tag": "GER"}, "slot_count": 4, "slots": [], "candidates": []},
                "localization": {
                    "entries": {
                        "GER": "\x11Y德意志国\x11!",
                        "ENG": "§BUnited Kingdom§!",
                        "SOV": "§RSoviet Union§!",
                        "partial_economic_mobilisation": "\x11YPartial Mobilisation\x11!",
                        "MODIFIER_PRODUCTION_SPEED_ARMS_FACTORY_FACTOR": "\x11YMilitary Factory\x11! construction speed",
                        "mefo_bills": "§Y§RMEFO Bills§!§!",
                        "MODIFIER_CONSUMER_GOODS_FACTOR": "§H消费品§!占比 §G-5.0%§!",
                        "empty_loc_idea": "\x11Y\x11!",
                        "fascism": "§Y法西斯主义§!",
                        "basic_machine_tools": "§G基础机床§!",
                    },
                },
                "world_live": {
                    "available": True,
                    "countries": [
                        {
                            "country_id": 1,
                            "tag": "GER",
                            "name": "\x11YGermany\x11!",
                            "ideology_group": "fascism",
                            "ideology_name": "§Y法西斯主义§!",
                            "ruling_party_name": "\x11RNSDAP\x11!",
                            "faction": {"key": "axis", "name": "\x11Y轴心国 Axis\x11!"},
                            "at_war": False,
                            "ideas": [
                                {
                                    "key": "partial_economic_mobilisation",
                                    "name": "\x11YPartial Economic Mobilisation\x11!",
                                    "group": "§Yeconomy§!",
                                    "effects": {
                                        "values": [
                                            {
                                                "key": "production_speed_arms_factory_factor",
                                                "value_decimal": "0.10000",
                                            }
                                        ]
                                    },
                                },
                                {
                                    "key": "mefo_bills",
                                    "group": "country",
                                    "effects": {
                                        "values": [
                                            {
                                                "key": "consumer_goods_factor",
                                                "value_decimal": "-0.05",
                                            }
                                        ]
                                    },
                                },
                                {
                                    "key": "empty_loc_idea",
                                    "name": "§GFallback Idea Name§!",
                                    "group": "country",
                                    "effects": {
                                        "values": [
                                            {
                                                "key": "custom_mod",
                                                "label": "\x11G军工产出\x11!",
                                                "value_decimal": "+15.0%",
                                            }
                                        ]
                                    },
                                },
                            ],
                            "researched_technologies": ["basic_machine_tools"],
                        },
                        {
                            "country_id": 2,
                            "tag": "ENG",
                            "name": "§BUnited Kingdom§!",
                            "ideology_group": "democratic",
                            "ideology_name": "§BConservatism§!",
                            "faction": {"key": "allies", "name": "§BAllies§!"},
                            "at_war": True,
                            "war_enemy_tags": ["§RJAP§!"],
                            "ideas": [],
                            "researched_technologies": [],
                        },
                        {
                            "country_id": 3,
                            "tag": "SOV",
                            "name": "§RSoviet Union§!",
                            "ideology_group": "communism",
                            "ideology_name": "\x11RStalinism\x11!",
                            "ideas": [],
                            "researched_technologies": [],
                        },
                    ],
                },
            }

            out_dir = troot / "session_out"
            res = wi.write_opening_world_files(state, out_dir, game_root=groot)
            self.assertTrue(res["available"])

            json_text = Path(res["json_path"]).read_text(encoding="utf-8")
            md_text = Path(res["md_path"]).read_text(encoding="utf-8")
            data = json.loads(json_text)

            for label, raw_text in (("world_opening.json", json_text), ("world_opening.md", md_text)):
                self.assertNotIn("\x11", raw_text, label)
                self.assertNotIn("\x12", raw_text, label)
                self.assertNotIn("§", raw_text, label)
                self.assertNotIn("YMilitary", raw_text, label)
                self.assertNotIn(" !", raw_text, label)

            ideas = data["player"]["ideas_and_modifiers"]
            self.assertEqual(ideas[0]["name"], "Partial Mobilisation")
            self.assertEqual(ideas[0]["group"], "economy")
            self.assertEqual(ideas[0]["modifiers"], ["Military Factory construction speed: 0.10000"])
            self.assertEqual(ideas[1]["name"], "MEFO Bills")
            self.assertEqual(ideas[1]["modifiers"], ["消费品占比 -5.0%: -0.05"])
            self.assertEqual(ideas[2]["name"], "Fallback Idea Name")
            self.assertEqual(ideas[2]["modifiers"], ["军工产出: +15.0%"])

            self.assertEqual(data["player"]["name"], "德意志国")
            self.assertEqual(data["player"]["ideology"], "法西斯主义")
            self.assertEqual(data["player"]["faction"], "轴心国 Axis")

            eng = next(c for c in data["stronger_countries"] if c["tag"] == "ENG")
            self.assertEqual(eng["name"], "United Kingdom")
            self.assertEqual(eng["ideology"], "Conservatism")
            self.assertEqual(eng["faction"], "Allies")
            self.assertEqual(eng["war_enemy_tags"], ["JAP"])

            self.assertIn("Military Factory construction speed: 0.10000", md_text)
            self.assertIn("| partial_economic_mobilisation | Partial Mobilisation | economy | Military Factory construction speed: 0.10000 |", md_text)
            self.assertIn("United Kingdom", md_text)
            self.assertIn("Allies", md_text)

            detail_ger = wi.inspect_world_domain(state, "GER", game_root=groot)
            self.assertEqual(detail_ger["country"]["ruling_party"], "NSDAP")
            self.assertEqual(detail_ger["country"]["faction"]["name"], "轴心国 Axis")
            self.assertEqual(detail_ger["country"]["researched_technologies"][0]["name"], "基础机床")
            self.assertEqual(
                detail_ger["country"]["ideas_and_modifiers"][0]["modifiers"],
                ["Military Factory construction speed: 0.10000"],
            )

            detail_majors = wi.inspect_world_domain(state, "majors", game_root=groot)
            eng_m = next(c for c in detail_majors["countries"] if c["tag"] == "ENG")
            self.assertEqual(eng_m["name"], "United Kingdom")
            self.assertEqual(eng_m["faction"], "Allies")

            brief = briefing.build_briefing(state)
            brief_world = brief["sections"]["diplomacy"]["opening_world_intel"]
            self.assertEqual(
                brief_world["player"]["ideas_and_modifiers"][0]["modifiers"],
                ["Military Factory construction speed: 0.10000"],
            )

            dig = sd.build_digest(state, sections=("world",))
            self.assertEqual(
                dig["domains"]["world"]["player"]["ideas_and_modifiers"][0]["modifiers"],
                ["Military Factory construction speed: 0.10000"],
            )


class WorldIntelOobTests(unittest.TestCase):
    def _minimal_state(self, tag="GER", unit_count=None):
        state = {
            "snapshot": {
                "session": {"id": f"s-{tag.lower()}"},
                "world": {"incarnation": 1},
                "state": {
                    "date": {"raw": 1, "year": 1936, "month": 1, "day": 1, "hour": 0},
                    "player_country": {"id": 1, "tag": tag},
                },
                "capabilities": {"actions": {"available": True, "allowed": ["time.wait"]}},
            },
            "research": {"country": {"id": 1, "tag": tag}, "slot_count": 4, "slots": [], "candidates": []},
        }
        if unit_count is not None:
            state["military"] = {
                "units": [{"id": f"u-{i:03d}", "province": 6521} for i in range(unit_count)],
            }
        return state

    def _write_oob_file(self, groot, name, *, divisions=0, ships=0):
        blocks = ["units = {"]
        for i in range(divisions):
            blocks.append(f'  division = {{ name = "Div {i}" location = 6521 division_template = "Inf" }}')
        if ships:
            blocks.append("  fleet = { navy = {")
            for i in range(ships):
                blocks.append(f'    ship = {{ name = "Ship {i}" definition = destroyer }}')
            blocks.append("  } }")
        blocks.append("}")
        (groot / "history" / "units" / f"{name}.txt").write_text("\n".join(blocks) + "\n", encoding="utf-8")

    def test_set_oob_and_naval_oob_dlc_branches_no_double_counting(self):
        with tempfile.TemporaryDirectory() as tmp:
            groot = Path(tmp) / "fake_hoi4"
            (groot / "history" / "countries").mkdir(parents=True)
            (groot / "history" / "states").mkdir(parents=True)
            (groot / "history" / "units").mkdir(parents=True)
            (groot / "dlc" / "dlc034_no_step_back").mkdir(parents=True)
            (groot / "integrated_dlc" / "dlc023_man_the_guns").mkdir(parents=True)

            (groot / "dlc" / "dlc034_no_step_back" / "dlc034.dlc").write_text(
                'name = "No Step Back"\n', encoding="utf-8"
            )
            (groot / "integrated_dlc" / "dlc023_man_the_guns" / "dlc023.dlc").write_text(
                'name = "Man the Guns"\n', encoding="utf-8"
            )

            (groot / "history" / "states" / "64-Brandenburg.txt").write_text(
                "state = { id = 64 history = { owner = GER industrial_complex = 10 arms_factory = 10 } }\n",
                encoding="utf-8",
            )
            (groot / "history" / "states" / "126-London.txt").write_text(
                "state = { id = 126 history = { owner = ENG industrial_complex = 12 arms_factory = 12 } }\n",
                encoding="utf-8",
            )
            (groot / "history" / "states" / "605-Sichuan.txt").write_text(
                "state = { id = 605 history = { owner = CHI industrial_complex = 5 arms_factory = 5 } }\n",
                encoding="utf-8",
            )

            (groot / "history" / "countries" / "GER - Germany.txt").write_text(
                'if = {\n'
                '  limit = { NOT = { has_dlc = "No Step Back" } }\n'
                '  set_oob = "GER_1936"\n'
                '}\n'
                'if = {\n'
                '  limit = { has_dlc = "No Step Back" }\n'
                '  set_oob = "GER_1936_nsb"\n'
                '}\n'
                'if = {\n'
                '  limit = { not = { has_dlc = "Man the Guns" } }\n'
                '  set_naval_oob = "GER_1936_naval"\n'
                '}\n'
                'if = {\n'
                '  limit = { has_dlc = "Man the Guns" }\n'
                '  set_naval_oob = "GER_1936_naval_mtg"\n'
                '}\n'
                '1939.1.1 = {\n'
                '  set_oob = "GER_1939_nsb"\n'
                '}\n',
                encoding="utf-8",
            )
            (groot / "history" / "countries" / "ENG - Britain.txt").write_text(
                'if = { limit = { NOT = { has_dlc = "No Step Back" has_dlc = "La Resistance" } } set_oob = "ENG_1936" }\n'
                'if = { limit = { NOT = { has_dlc = "No Step Back" } has_dlc = "La Resistance" } set_oob = "ENG_1936_LaR" }\n'
                'if = { limit = { NOT = { has_dlc = "La Resistance" } has_dlc = "No Step Back" } set_oob = "ENG_1936_nsb" }\n'
                'if = { limit = { has_dlc = "La Resistance" has_dlc = "No Step Back" } set_oob = "ENG_1936_nsb_LaR" }\n'
                'if = { limit = { has_dlc = "Man the Guns" } set_naval_oob = "ENG_1936_Naval" else = { set_naval_oob = "ENG_1936_Naval_Legacy" } }\n',
                encoding="utf-8",
            )
            (groot / "history" / "countries" / "CHI - China.txt").write_text(
                'IF = {\n'
                '  limit = { has_dlc = "No Compromise, No Surrender" }\n'
                '  set_oob = "CHI_1936_sea"\n'
                '  else = { set_oob = "CHI_1936" }\n'
                '}\n',
                encoding="utf-8",
            )

            self._write_oob_file(groot, "GER_1936", divisions=24)
            self._write_oob_file(groot, "GER_1936_nsb", divisions=30)
            self._write_oob_file(groot, "GER_1939_nsb", divisions=99)
            self._write_oob_file(groot, "GER_1936_naval", ships=20)
            self._write_oob_file(groot, "GER_1936_naval_mtg", ships=38)

            self._write_oob_file(groot, "ENG_1936", divisions=31)
            self._write_oob_file(groot, "ENG_1936_LaR", divisions=33)
            self._write_oob_file(groot, "ENG_1936_nsb", divisions=36)
            self._write_oob_file(groot, "ENG_1936_nsb_LaR", divisions=38)
            self._write_oob_file(groot, "ENG_1936_Naval", ships=239)
            self._write_oob_file(groot, "ENG_1936_Naval_Legacy", ships=235)

            self._write_oob_file(groot, "CHI_1936", divisions=57)
            self._write_oob_file(groot, "CHI_1936_sea", divisions=85)

            cat = wi.load_world_opening_catalog(str(groot))
            self.assertEqual(cat["GER"]["starting_divisions"], 30)
            self.assertEqual(cat["GER"]["starting_ships"], 38)
            self.assertEqual(cat["ENG"]["starting_divisions"], 36)
            self.assertEqual(cat["ENG"]["starting_ships"], 239)
            self.assertEqual(cat["CHI"]["starting_divisions"], 57)

            # Without dlc/ directory (cannot determine DLCs), mutually exclusive branches
            # must still select one modern/non-empty OOB and never sum across branches.
            groot_no_dlc = Path(tmp) / "fake_hoi4_no_dlc"
            (groot_no_dlc / "history" / "countries").mkdir(parents=True)
            (groot_no_dlc / "history" / "states").mkdir(parents=True)
            (groot_no_dlc / "history" / "units").mkdir(parents=True)
            (groot_no_dlc / "history" / "states" / "64-Brandenburg.txt").write_text(
                "state = { id = 64 history = { owner = GER industrial_complex = 10 arms_factory = 10 } }\n",
                encoding="utf-8",
            )
            (groot_no_dlc / "history" / "countries" / "GER - Germany.txt").write_text(
                (groot / "history" / "countries" / "GER - Germany.txt").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            self._write_oob_file(groot_no_dlc, "GER_1936", divisions=24)
            self._write_oob_file(groot_no_dlc, "GER_1936_nsb", divisions=30)
            self._write_oob_file(groot_no_dlc, "GER_1936_naval", ships=20)
            self._write_oob_file(groot_no_dlc, "GER_1936_naval_mtg", ships=38)

            cat_no_dlc = wi.load_world_opening_catalog(str(groot_no_dlc))
            self.assertEqual(cat_no_dlc["GER"]["starting_divisions"], 30)
            self.assertEqual(cat_no_dlc["GER"]["starting_ships"], 38)

    def test_missing_oob_returns_none_and_renders_unknown_while_empty_oob_returns_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            groot = troot / "fake_hoi4"
            (groot / "history" / "countries").mkdir(parents=True)
            (groot / "history" / "states").mkdir(parents=True)
            (groot / "history" / "units").mkdir(parents=True)

            (groot / "history" / "states" / "455-Jordan.txt").write_text(
                "state = { id = 455 history = { owner = JOR industrial_complex = 1 } }\n",
                encoding="utf-8",
            )
            (groot / "history" / "states" / "8-Lux.txt").write_text(
                "state = { id = 8 history = { owner = LUX industrial_complex = 1 } }\n",
                encoding="utf-8",
            )
            (groot / "history" / "states" / "126-London.txt").write_text(
                "state = { id = 126 history = { owner = ENG industrial_complex = 20 arms_factory = 20 } }\n",
                encoding="utf-8",
            )

            (groot / "history" / "countries" / "JOR - Jordan.txt").write_text(
                "set_research_slots = 2\n", encoding="utf-8"
            )
            (groot / "history" / "countries" / "LUX - Luxemburg.txt").write_text(
                'oob = "LUX_1936"\nset_research_slots = 2\n', encoding="utf-8"
            )
            (groot / "history" / "countries" / "ENG - Britain.txt").write_text(
                'set_oob = "MISSING_ENG_OOB"\nset_research_slots = 4\n', encoding="utf-8"
            )
            self._write_oob_file(groot, "LUX_1936", divisions=0)

            cat = wi.load_world_opening_catalog(str(groot))
            self.assertIsNone(cat["JOR"]["starting_divisions"])
            self.assertIsNone(cat["JOR"]["starting_ships"])
            self.assertIsNone(cat["ENG"]["starting_divisions"])
            self.assertEqual(cat["LUX"]["starting_divisions"], 0)
            self.assertEqual(cat["LUX"]["starting_ships"], 0)

            res_jor = wi.write_opening_world_files(self._minimal_state("JOR"), troot / "out_jor", game_root=groot)
            md_jor = Path(res_jor["md_path"]).read_text(encoding="utf-8")
            self.assertIsNone(res_jor["player"]["starting_divisions"])
            self.assertIn("初始陆军师：未知", md_jor)
            self.assertIn("| ENG | Britain | major |", md_jor)
            self.assertIn("| 未知 | 4 |", md_jor)
            self.assertNotIn("None", md_jor)

            res_lux = wi.write_opening_world_files(self._minimal_state("LUX"), troot / "out_lux", game_root=groot)
            md_lux = Path(res_lux["md_path"]).read_text(encoding="utf-8")
            self.assertEqual(res_lux["player"]["starting_divisions"], 0)
            self.assertIn("初始陆军师：0", md_lux)

    def test_live_military_units_crosscheck_and_calibration(self):
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            groot = troot / "fake_hoi4"
            (groot / "history" / "countries").mkdir(parents=True)
            (groot / "history" / "states").mkdir(parents=True)
            (groot / "history" / "units").mkdir(parents=True)
            (groot / "history" / "states" / "64-Brandenburg.txt").write_text(
                "state = { id = 64 history = { owner = GER industrial_complex = 10 arms_factory = 10 } }\n",
                encoding="utf-8",
            )
            (groot / "history" / "countries" / "GER - Germany.txt").write_text(
                'set_oob = "GER_1936_nsb"\nset_research_slots = 4\n', encoding="utf-8"
            )
            self._write_oob_file(groot, "GER_1936_nsb", divisions=30)

            exact = wi.build_opening_world_intel(self._minimal_state("GER", unit_count=30), game_root=groot)
            self.assertEqual(exact["dlc_detection_source"], "disk_dlc_catalog")
            self.assertEqual(exact["player"]["starting_divisions"], 30)
            self.assertEqual(exact["player"]["live_divisions"], 30)
            self.assertEqual(exact["player"]["live_as_of_date"], "1936-01-01")
            self.assertEqual(exact["player"]["divisions_source"], "static_oob_verified_with_live")
            self.assertIn("divisions_baseline_note", exact["player"])

            # Mid-game save (1938-05-01, 55 live divisions vs 30 opening OOB): keep starting_divisions=30 intact!
            mid_state = self._minimal_state("GER", unit_count=55)
            mid_state["snapshot"]["state"]["date"] = {"raw": 20000, "year": 1938, "month": 5, "day": 1, "hour": 12}
            mid_out = wi.write_opening_world_files(mid_state, troot / "out_mid", game_root=groot)
            self.assertEqual(mid_out["dlc_detection_source"], "disk_dlc_catalog")
            self.assertEqual(mid_out["player"]["starting_divisions"], 30)
            self.assertEqual(mid_out["player"]["live_divisions"], 55)
            self.assertEqual(mid_out["player"]["live_as_of_date"], "1938-05-01")
            self.assertIn("30", mid_out["player"]["divisions_baseline_note"])
            self.assertIn("55", mid_out["player"]["divisions_baseline_note"])
            json_mid = json.loads(Path(mid_out["json_path"]).read_text(encoding="utf-8"))
            self.assertEqual(json_mid["dlc_detection_source"], "disk_dlc_catalog")
            self.assertEqual(json_mid["player"]["starting_divisions"], 30)
            self.assertEqual(json_mid["player"]["live_divisions"], 55)
            self.assertEqual(json_mid["player"]["live_as_of_date"], "1938-05-01")
            md_mid = Path(mid_out["md_path"]).read_text(encoding="utf-8")
            self.assertIn("初始陆军师：30（当前实时：55，截至 1938-05-01）", md_mid)
            self.assertIn("disk_dlc_catalog", md_mid)

            (groot / "history" / "countries" / "GER - Germany.txt").write_text(
                "set_research_slots = 4\n", encoding="utf-8"
            )
            wi.load_world_opening_catalog.cache_clear()
            fallback = wi.build_opening_world_intel(self._minimal_state("GER", unit_count=18), game_root=groot)
            self.assertIsNone(fallback["player"]["starting_divisions"])
            self.assertEqual(fallback["player"]["live_divisions"], 18)
            self.assertEqual(fallback["player"]["live_as_of_date"], "1936-01-01")
            self.assertEqual(fallback["player"]["divisions_source"], "live_military_units")

    def test_real_game_root_major_oob_counts(self):
        real_root = ROOT.parent
        if not (real_root / "history" / "countries").is_dir():
            self.skipTest("HOI4 static files unavailable")
        cat = wi.load_world_opening_catalog(str(real_root))
        self.assertEqual(cat["GER"]["starting_divisions"], 30)
        for tag in ("GER", "SOV", "ENG", "FRA", "USA", "JAP", "ITA", "CHI"):
            self.assertIn(tag, cat)
            self.assertIsInstance(cat[tag]["starting_divisions"], int, tag)
            self.assertGreater(cat[tag]["starting_divisions"], 0, tag)
            self.assertIsInstance(cat[tag]["starting_ships"], int, tag)
            self.assertGreater(cat[tag]["starting_ships"], 0, tag)

        intel = wi.build_opening_world_intel(self._minimal_state("GER", unit_count=30), game_root=real_root)
        self.assertEqual(intel["player"]["starting_divisions"], 30)
        self.assertEqual(intel["player"]["divisions_source"], "static_oob_verified_with_live")
        if "LUX" in cat:
            self.assertEqual(cat["LUX"]["starting_divisions"], 0)
        if "JOR" in cat:
            self.assertIsNone(cat["JOR"]["starting_divisions"])


if __name__ == "__main__":
    unittest.main()
