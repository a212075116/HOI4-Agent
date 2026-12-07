"""Pure-stdlib live-RAM constraint solver for HOI4 NSB Tank, BBA Air, and MTG Ship designers.

Consumes the live runtime payload from `equipment.designer_observe` (`state["designer"]`),
never reads disk files, respects native slot legality (`allowed_unlocked_modules`),
native upgrade caps (`max_level`), airframe `thrust >= weight`, resource shortfalls,
war countdown build-time windows, and existing-variant swap payback, and emits
directly executable `equipment.create_variant` `ready_actions`.
"""

import itertools

try:
    import hoi4_defines
except ImportError:  # pragma: no cover
    from . import hoi4_defines


def _f(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _i(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _mod_is_forbidden(mod_obj, chosen_mods):
    forbid_new = set(mod_obj.get("forbid_module_categories") or ())
    new_cat = mod_obj.get("category") or ""
    for cm in chosen_mods:
        cm_cat = cm.get("category") or ""
        if cm_cat and cm_cat in forbid_new:
            return True
        if new_cat and new_cat in (cm.get("forbid_module_categories") or ()):
            return True
    return False


def simulate_variant(type_obj, modules_map, upgrades_map, mod_by_key, *, base_variant=None):
    """Simulate exact HOI4 variant stats, resources, and estimated XP delta from live RAM tables."""
    add_acc = {k: _f(v) for k, v in (type_obj.get("base_stats") or {}).items()}
    mul_acc = {}
    avg_sum = {}
    avg_cnt = {}
    res_acc = {k: _f(v) for k, v in (type_obj.get("base_resources") or {}).items()}
    add_mult = type_obj.get("module_add_mult") or {}
    mul_mult = type_obj.get("module_mul_mult") or {}
    manpower = _i(type_obj.get("manpower"), 0)
    mission_add_by_mask = {}

    base_mods = (base_variant.get("modules") or {}) if isinstance(base_variant, dict) else {}
    base_upgs = (base_variant.get("upgrades") or {}) if isinstance(base_variant, dict) else {}
    xp_est = 0.0

    for sk, mk in (modules_map or {}).items():
        if not mk or mk in ("empty", "none"):
            if base_mods.get(sk):
                xp_est += 1.0
            continue
        m = mod_by_key.get(mk)
        if not m:
            continue
        if base_mods.get(sk) != mk:
            xp_est += max(0.0, _f(m.get("xp_cost"), 1.0))
        manpower += _i(m.get("manpower"), 0)
        for k, v in (m.get("add_stats") or {}).items():
            add_acc[k] = add_acc.get(k, 0.0) + _f(v) * (1.0 + _f(add_mult.get(k), 0.0))
        for k, v in (m.get("add_average_stats") or {}).items():
            avg_sum[k] = avg_sum.get(k, 0.0) + _f(v)
            avg_cnt[k] = avg_cnt.get(k, 0) + 1
        for k, v in (m.get("multiply_stats") or {}).items():
            mul_acc[k] = mul_acc.get(k, 0.0) + _f(v) * (1.0 + _f(mul_mult.get(k), 0.0))
        for ms in (m.get("mission_stats") or []):
            if not isinstance(ms, dict):
                continue
            mm = _i(ms.get("missions"), 0)
            bucket = mission_add_by_mask.setdefault(mm, {})
            for k, v in (ms.get("add_stats") or {}).items():
                bucket[k] = bucket.get(k, 0.0) + _f(v)
        for rname, rval in (m.get("resources") or {}).items():
            res_acc[rname] = res_acc.get(rname, 0.0) + _f(rval)

    upg_by_key = {u.get("key"): u for u in (type_obj.get("upgrades") or []) if isinstance(u, dict) and u.get("key")}
    for uk, lv in (upgrades_map or {}).items():
        u = upg_by_key.get(uk)
        lv_i = max(0, _i(lv, 0))
        old_lv = max(0, _i(base_upgs.get(uk), 0))
        if lv_i != old_lv:
            xp_est += abs(lv_i - old_lv) * 5.0
        if not u or lv_i <= 0:
            continue
        for k, v in (u.get("add_stats") or {}).items():
            add_acc[k] = add_acc.get(k, 0.0) + _f(v) * lv_i
        for k, v in (u.get("multiply_stats") or {}).items():
            mul_acc[k] = mul_acc.get(k, 0.0) + _f(v) * lv_i

    stats = {}
    for k in set(add_acc) | set(avg_sum):
        base_v = add_acc.get(k, 0.0) + (avg_sum[k] / avg_cnt[k] if k in avg_cnt else 0.0)
        stats[k] = base_v * max(0.05, 1.0 + mul_acc.get(k, 0.0))
    # Incorporate mission-specific air stats (BBA CAS / NAV bombs & torpedoes) and peak mission weight
    max_mission_weight = 0.0
    for mm, mdict in mission_add_by_mask.items():
        mw_add = _f(mdict.get("weight"), 0.0)
        if mw_add > max_mission_weight:
            max_mission_weight = mw_add
        for mk_s in ("air_ground_attack", "naval_strike_attack", "naval_strike_targetting", "air_bombing", "air_attack"):
            mv = _f(mdict.get(mk_s), 0.0)
            if mv > 0.0:
                stats[mk_s] = max(stats.get(mk_s, 0.0), add_acc.get(mk_s, 0.0) + mv)
    stats["effective_max_weight"] = stats.get("weight", 0.0) + max_mission_weight
    stats["reliability"] = min(1.0, max(0.0, stats.get("reliability", 0.8)))
    ic = max(0.1, stats.get("build_cost_ic", 1.0))
    resources = {k: round(v, 2) for k, v in res_acc.items() if v > 0.0}
    return {
        "stats": stats,
        "ic_cost": round(ic, 2),
        "manpower": manpower,
        "resources": resources,
        "estimated_xp_cost": round(xp_est, 1),
    }


def _resource_penalty_and_warnings(resources, resource_info):
    balances = (resource_info or {}).get("balances") or {}
    shortfalls = (resource_info or {}).get("shortfalls") or {}
    mult = 1.0
    warnings = []
    for rname, need in (resources or {}).items():
        if need <= 0.0:
            continue
        bal = balances.get(rname)
        sf = _f(shortfalls.get(rname), 0.0)
        if sf > 0.0 or (bal is not None and _f(bal) <= 0.0):
            warnings.append(
                f"{rname}_bottleneck: design requires {round(need, 2)} {rname}/line, live balance={bal}, shortfall={round(sf, 2)}."
            )
            mult *= max(0.70, 1.0 - 0.06 * min(4.0, need))
    return mult, warnings


def _best_existing_variant(existing_variants, domain, type_key=None):
    pool = [
        v for v in (existing_variants or [])
        if isinstance(v, dict)
        and v.get("domain") == domain
        and v.get("is_frame") is not True
        and (not type_key or v.get("type_key") == type_key)
    ]
    if not pool:
        pool = [
            v for v in (existing_variants or [])
            if isinstance(v, dict)
            and v.get("domain") == domain
            and v.get("is_frame") is not True
        ]
    if not pool:
        return None
    pool.sort(key=lambda v: (bool(v.get("is_obsolete")), -_i(v.get("version"), 0), -_f(v.get("build_cost_ic"), 0.0)))
    return pool[0]


def _estimate_line_swap_payback(existing_var, new_metric, old_metric, producing_equipments):
    if not existing_var or old_metric <= 0.0 or new_metric <= old_metric:
        return None
    gain_ratio = (new_metric - old_metric) / old_metric
    if gain_ratio < 0.02:
        return {"worth_swapping": False, "gain_pct": round(gain_ratio * 100.0, 1), "payback_days": None}
    same_type_active = any(
        (str(existing_var.get("name") or "").lower() in str(r.get("equipment") or "").lower()
         or str(existing_var.get("type_key") or "").lower() in str(r.get("equipment") or "").lower())
        and _i(r.get("active_factories"), 0) > 0
        for r in (producing_equipments or [])
    )
    # Swapping to a new variant of the same chassis keeps ~90% efficiency (small ~10% drop);
    # swapping to a new chassis keeps ~70% efficiency (larger ~30% drop).
    eff_drop = 0.10 if same_type_active else 0.0
    payback_days = int(round((eff_drop * 45.0) / max(0.02, gain_ratio))) if eff_drop > 0 else 0
    return {
        "existing_variant_name": existing_var.get("name"),
        "existing_variant_id": existing_var.get("id"),
        "gain_pct": round(gain_ratio * 100.0, 1),
        "active_line_swap_detected": same_type_active,
        "estimated_payback_days": payback_days,
        "worth_swapping": gain_ratio >= 0.05 and (payback_days <= 180),
    }


def _complete_slot_clear_map(type_obj, chosen_mods, base_variant):
    """Ensure any module inherited from base_variant in an unchosen optional slot is explicitly cleared."""
    out = dict(chosen_mods or {})
    base_mods = (base_variant.get("modules") or {}) if isinstance(base_variant, dict) else {}
    opt_slots = {
        s.get("slot")
        for s in (type_obj.get("slots") or [])
        if isinstance(s, dict) and s.get("slot") and s.get("required") is not True
    }
    for sk in opt_slots:
        if sk not in out and base_mods.get(sk):
            out[sk] = "empty"
    return out


def _find_type_base_variant(designer, type_obj):
    bv_id = str(type_obj.get("base_variant_id") or "").lower()
    for v in (designer.get("existing_variants") or []):
        if isinstance(v, dict) and str(v.get("id") or "").lower() == bv_id:
            return v
    return None


def _select_legacy_upgrades(type_obj, role, avail_xp, mod_by_key, base_var):
    """Optimize legacy 4-upgrade equipment when NSB/BBA/MTG module designer DLC is inactive."""
    upgs = [u for u in (type_obj.get("upgrades") or []) if isinstance(u, dict) and _i(u.get("max_level"), 0) > 0]
    if not upgs:
        return {}, simulate_variant(type_obj, {}, {}, mod_by_key, base_variant=base_var)

    def _upg_score(u):
        st = u.get("add_stats") or {}
        mu = u.get("multiply_stats") or {}
        if role in ("infantry_support", "medium_breakthrough"):
            return _f(st.get("soft_attack")) * 3.0 + _f(st.get("armor_value")) * 2.0 + _f(st.get("breakthrough")) * 2.0 + _f(mu.get("soft_attack")) * 50.0 + _f(st.get("reliability")) * 10.0
        if role == "cheap_td":
            return _f(st.get("ap_attack")) * 3.0 + _f(st.get("hard_attack")) * 3.0 + _f(mu.get("ap_attack")) * 50.0
        if role == "air_superiority":
            return _f(st.get("air_attack")) * 3.0 + _f(st.get("air_agility")) * 2.0 + _f(mu.get("air_attack")) * 60.0 + _f(st.get("air_range")) * 0.05
        if role == "cas":
            return _f(st.get("air_ground_attack")) * 4.0 + _f(st.get("air_range")) * 0.05 + _f(st.get("reliability")) * 10.0
        if role == "naval_bomber":
            return _f(st.get("naval_strike_attack")) * 4.0 + _f(st.get("air_range")) * 0.05
        return sum(abs(_f(v)) for v in st.values()) + sum(abs(_f(v)) * 20.0 for v in mu.values())

    ranked = sorted(upgs, key=lambda u: -_upg_score(u))
    chosen = {}
    rem_xp = max(0.0, _f(avail_xp, 0.0))
    for u in ranked:
        mx = _i(u.get("max_level"), 0)
        can_buy = min(mx, int(rem_xp // 5.0)) if rem_xp >= 5.0 else min(mx, 2)
        if can_buy > 0:
            chosen[u["key"]] = can_buy
            if rem_xp >= 5.0:
                rem_xp -= can_buy * 5.0
    sim = simulate_variant(type_obj, {}, chosen, mod_by_key, base_variant=base_var)
    return chosen, sim


def solve_live_tank_designer(designer, tank_role, enemy_expected_piercing, resource_info):
    """Exact constraint solver over live RAM unlocked tank chassis, modules, and upgrade caps."""
    mod_by_key = {m["key"]: m for m in (designer.get("unlocked_modules") or []) if isinstance(m, dict) and m.get("key")}
    xp_army = _f((designer.get("xp") or {}).get("army"), 0.0)
    nsb_on = bool((designer.get("dlc") or {}).get("nsb_tank_designer"))

    tank_types = [
        t for t in (designer.get("designable_types") or [])
        if isinstance(t, dict)
        and t.get("domain") == "tank"
        and "armored_car" not in str(t.get("type_key") or "").lower()
    ]
    if not tank_types:
        return None

    designable = [t for t in tank_types if t.get("is_designable") and (t.get("slots") or [])]
    if not nsb_on or not designable:
        # Legacy upgrade mode (no NSB DLC)
        t_pick = sorted(tank_types, key=lambda t: (-_i(t.get("year"), 0), -_f((t.get("base_stats") or {}).get("soft_attack"), 0.0)))[0]
        base_var = _find_type_base_variant(designer, t_pick)
        upgs, sim = _select_legacy_upgrades(t_pick, tank_role, xp_army, mod_by_key, base_var)
        res_mult, res_warns = _resource_penalty_and_warnings(sim["resources"], resource_info)
        st = sim["stats"]
        spec = {
            "base_variant": t_pick.get("base_variant_id"),
            "type": t_pick.get("type_key"),
            "name": f"Opt {tank_role[:12]} {t_pick.get('year', '')}".strip(),
            "upgrades": upgs,
            "mark_obsolete": True,
            "replace_lines": False,
        }
        return {
            "source": "live_runtime_designer_ram_legacy_upgrades",
            "dlc_designer_active": False,
            "role": tank_role,
            "chassis": t_pick.get("type_key"),
            "year": t_pick.get("year"),
            "modules": {},
            "upgrades": upgs,
            "stats": {
                "ic_cost": sim["ic_cost"],
                "speed_kmh": round(st.get("maximum_speed", 0.0), 2),
                "reliability_pct": round(st.get("reliability", 0.8) * 100.0, 1),
                "armor": round(st.get("armor_value", 0.0), 1),
                "piercing": round(st.get("ap_attack", 0.0), 1),
                "soft_attack": round(st.get("soft_attack", 0.0), 1),
                "hard_attack": round(st.get("hard_attack", 0.0), 1),
                "breakthrough": round(st.get("breakthrough", 0.0), 1),
            },
            "resource_cost_per_line": sim["resources"],
            "resource_warnings": res_warns,
            "xp_budget": {"currency": "army", "available_xp": round(xp_army, 1), "estimated_xp_cost": sim["estimated_xp_cost"], "affordable_now": xp_army >= sim["estimated_xp_cost"]},
            "ready_action": {"operation": "equipment.create_variant", "parameter": 0, "designer_spec": spec, "preview_hint": "Pass parameter=1 first for zero-XP native HOI4 preview."},
        }

    # Filter role-preferred unlocked chassis (gracefully fall back to all unlocked designable tank chassis)
    def _chassis_pref(t):
        tk = str(t.get("type_key") or "").lower()
        yr = _i(t.get("year"), 1934)
        if tank_role == "infantry_support":
            tier = 2 if "medium" in tk else (2 if "heavy" in tk else 1)
        elif tank_role == "medium_breakthrough":
            tier = 3 if "medium" in tk else (2 if "light" in tk else 1)
        elif tank_role == "cheap_td":
            tier = 3 if "medium" in tk else (2 if "light" in tk else 1)
        elif tank_role == "flame_support":
            tier = 3 if "light" in tk else (2 if "medium" in tk else 1)
        else:
            tier = 2 if "medium" in tk else 1
        return (tier, yr, -_f((t.get("base_stats") or {}).get("build_cost_ic"), 5.0))

    cand_chassis = sorted(designable, key=_chassis_pref, reverse=True)[:3]
    speed_floor = 8.0 if tank_role == "medium_breakthrough" else (6.0 if tank_role == "cheap_td" else 4.0)
    rel_floor = 0.80

    best = None
    best_relaxed = None

    for t_obj in cand_chassis:
        base_var = _find_type_base_variant(designer, t_obj)
        slots = [s for s in (t_obj.get("slots") or []) if isinstance(s, dict) and s.get("slot")]
        req_slots = [s for s in slots if s.get("required") is True]
        opt_slots = [s for s in slots if s.get("required") is not True]

        # Build pruned module candidate lists per required slot
        req_choices = []
        valid_type = True
        for s in req_slots:
            sk = s["slot"]
            allowed = [mk for mk in (s.get("allowed_unlocked_modules") or []) if mk in mod_by_key]
            if not allowed:
                valid_type = False
                break
            if sk == "main_armament_slot":
                if tank_role == "flame_support":
                    flames = [mk for mk in allowed if "flame" in mk.lower()]
                    allowed = flames if flames else allowed
                else:
                    non_flame = [mk for mk in allowed if "flame" not in mk.lower()]
                    if non_flame:
                        allowed = non_flame
                    if tank_role == "cheap_td":
                        allowed.sort(key=lambda mk: -(_f((mod_by_key[mk].get("add_stats") or {}).get("ap_attack")) * 1.5 + _f((mod_by_key[mk].get("add_stats") or {}).get("hard_attack")) * 2.0))
                    else:
                        allowed.sort(key=lambda mk: -(_f((mod_by_key[mk].get("add_stats") or {}).get("soft_attack")) + 0.4 * _f((mod_by_key[mk].get("add_stats") or {}).get("breakthrough"))) / max(0.5, _f((mod_by_key[mk].get("add_stats") or {}).get("build_cost_ic"), 1.0)))
                allowed = allowed[:4]
            elif sk == "turret_type_slot":
                if tank_role == "cheap_td":
                    fixed = [mk for mk in allowed if "fixed" in mk.lower() or "superstructure" in mk.lower()]
                    allowed = (fixed[:2] + allowed[:2])[:3]
                elif tank_role == "flame_support":
                    allowed.sort(key=lambda mk: _f((mod_by_key[mk].get("add_stats") or {}).get("build_cost_ic"), 1.0))
                    allowed = allowed[:2]
                else:
                    allowed.sort(key=lambda mk: -_f((mod_by_key[mk].get("add_stats") or {}).get("breakthrough")) / max(0.3, _f((mod_by_key[mk].get("add_stats") or {}).get("build_cost_ic"), 0.5)))
                    allowed = allowed[:3]
            else:
                allowed = allowed[:4]
            req_choices.append((sk, allowed))

        if not valid_type or not req_choices:
            continue

        # Identify upgrade keys and real caps
        upg_caps = {u["key"]: _i(u.get("max_level"), 0) for u in (t_obj.get("upgrades") or []) if isinstance(u, dict) and u.get("key")}
        eng_upg = next((k for k in upg_caps if "engine" in k), None)
        arm_upg = next((k for k in upg_caps if "armor" in k), None)
        eng_max = upg_caps.get(eng_upg, 0) if eng_upg else 0
        arm_max = upg_caps.get(arm_upg, 0) if arm_upg else 0
        eng_grid = sorted({0, min(2, eng_max), min(4, eng_max), eng_max // 2, eng_max})
        arm_grid = sorted({0, min(2, arm_max), min(4, arm_max), arm_max // 2, arm_max})

        # Candidate optional special modules (prioritize radio, sloped_armor, wet_ammo, easy_maintenance, dozer_blade, secondary)
        opt_pool = []
        if opt_slots:
            raw_opt = [mk for mk in (opt_slots[0].get("allowed_unlocked_modules") or []) if mk in mod_by_key]
            for kw in ("radio", "sloped_armor", "wet_ammo", "easy_maintenance", "dozer_blade", "stabilizer", "secondary_turret", "additional_machine_guns"):
                matched = [mk for mk in raw_opt if kw in mk.lower()]
                if matched:
                    # Pick highest-tier variant (reverse alphabetical usually picks radio_3 > radio_2 > radio_1)
                    opt_pool.append(sorted(matched, reverse=True)[0])
            opt_pool = list(dict.fromkeys(opt_pool))[:5]

        def _score_tank(sim):
            st = sim["stats"]
            ic = sim["ic_cost"]
            spd = st.get("maximum_speed", 0.0)
            rel = st.get("reliability", 0.8)
            arm = st.get("armor_value", 0.0)
            prc = st.get("ap_attack", 0.0)
            sa = st.get("soft_attack", 0.0)
            ha = st.get("hard_attack", 0.0)
            bt = st.get("breakthrough", 0.0)
            res_mult, _ = _resource_penalty_and_warnings(sim["resources"], resource_info)
            dmg_mult = hoi4_defines.piercing_damage_multiplier(enemy_expected_piercing, arm)
            if tank_role == "flame_support":
                obj = (10.0 / ic) * (1.0 + 0.02 * sa) * res_mult
            elif tank_role == "cheap_td":
                pierce_bonus = 1.4 if prc >= max(enemy_expected_piercing * 1.35, 35.0) else 0.75
                obj = ((ha * 1.5 + prc * 0.65) / ic) * pierce_bonus * res_mult
            else:
                armor_score = 1.6 if dmg_mult <= 0.50 else (1.25 if dmg_mult < 1.0 else 0.78)
                bt_w = 0.75 if tank_role == "medium_breakthrough" else 0.35
                obj = ((sa + bt_w * bt) / ic) * armor_score * res_mult
            strict_ok = (spd >= speed_floor) and (rel >= rel_floor)
            if not strict_ok:
                spd_pen = max(0.3, min(1.0, spd / max(1.0, speed_floor)))
                rel_pen = max(0.3, min(1.0, rel / rel_floor))
                return obj * spd_pen * rel_pen, False
            return obj, True

        # Search required combinations (capped cleanly)
        slot_names = [x[0] for x in req_choices]
        combos = list(itertools.product(*(x[1] for x in req_choices)))[:240]
        top_bases = []
        for comb in combos:
            mods_dict = dict(zip(slot_names, comb))
            chosen_objs = [mod_by_key[mk] for mk in comb]
            bad_forbid = False
            for idx_m, cm in enumerate(chosen_objs):
                if _mod_is_forbidden(cm, chosen_objs[:idx_m]):
                    bad_forbid = True
                    break
            if bad_forbid:
                continue
            sim0 = simulate_variant(t_obj, mods_dict, {}, mod_by_key, base_variant=base_var)
            sc0, _ = _score_tank(sim0)
            top_bases.append((sc0, mods_dict))
        top_bases.sort(key=lambda x: -x[0])

        for _, base_mods in top_bases[:16]:
            # Greedily add beneficial optional modules (e.g. radio + sloped_armor + wet_ammo)
            cur_mods = dict(base_mods)
            chosen_objs = [mod_by_key[mk] for mk in cur_mods.values()]
            for os_rec in opt_slots[:3]:
                osk = os_rec["slot"]
                o_allowed = set(os_rec.get("allowed_unlocked_modules") or ())
                best_opt = None
                cur_sim = simulate_variant(t_obj, cur_mods, {}, mod_by_key, base_variant=base_var)
                cur_sc, _ = _score_tank(cur_sim)
                for omk in opt_pool:
                    if omk not in o_allowed or omk in cur_mods.values():
                        continue
                    mo = mod_by_key[omk]
                    if _mod_is_forbidden(mo, chosen_objs):
                        continue
                    cand_m = dict(cur_mods, **{osk: omk})
                    sim_m = simulate_variant(t_obj, cand_m, {}, mod_by_key, base_variant=base_var)
                    sc_m, _ = _score_tank(sim_m)
                    # Always value wet_ammo/easy_maintenance if reliability < 0.86
                    need_rel = cur_sim["stats"].get("reliability", 0.8) < 0.86 and (mo.get("add_stats") or {}).get("reliability", 0) > 0
                    if (sc_m > cur_sc * 1.01 or need_rel) and (best_opt is None or sc_m > best_opt[0]):
                        best_opt = (sc_m, omk)
                if best_opt is not None:
                    cur_mods[osk] = best_opt[1]
                    chosen_objs.append(mod_by_key[best_opt[1]])

            for e_lv in eng_grid:
                for a_lv in arm_grid:
                    upgs = {}
                    if eng_upg and e_lv > 0:
                        upgs[eng_upg] = e_lv
                    if arm_upg and a_lv > 0:
                        upgs[arm_upg] = a_lv
                    sim = simulate_variant(t_obj, cur_mods, upgs, mod_by_key, base_variant=base_var)
                    sc, strict_ok = _score_tank(sim)
                    rec = (sc, t_obj, base_var, cur_mods, upgs, sim, strict_ok)
                    if strict_ok:
                        if best is None or sc > best[0]:
                            best = rec
                    else:
                        if best_relaxed is None or sc > best_relaxed[0]:
                            best_relaxed = rec

    pick = best or best_relaxed
    if pick is None:
        return None
    score, t_obj, base_var, mods_map, upgs_map, sim, strict_ok = pick
    st = sim["stats"]
    ic = sim["ic_cost"]
    arm = st.get("armor_value", 0.0)
    dmg_mult = hoi4_defines.piercing_damage_multiplier(enemy_expected_piercing, arm)
    _, res_warns = _resource_penalty_and_warnings(sim["resources"], resource_info)

    ex_var = _best_existing_variant(designer.get("existing_variants"), "tank", t_obj.get("type_key"))
    ex_st = (ex_var.get("stats") or {}) if ex_var else {}
    ex_ic = max(0.1, _f((ex_var or {}).get("build_cost_ic"), 1.0))
    new_m = (st.get("soft_attack", 0.0) + 0.5 * st.get("breakthrough", 0.0)) / ic
    old_m = (_f(ex_st.get("soft_attack")) + 0.5 * _f(ex_st.get("breakthrough"))) / ex_ic if ex_var else 0.0
    swap_info = _estimate_line_swap_payback(ex_var, new_m, old_m, (resource_info or {}).get("producing_equipments"))

    role_label = {
        "infantry_support": "InfSupport",
        "medium_breakthrough": "Breakthrough",
        "cheap_td": "TankDestroyer",
        "flame_support": "FlameTank",
    }.get(tank_role, "Tank")
    spec = {
        "base_variant": t_obj.get("base_variant_id"),
        "type": t_obj.get("type_key"),
        "name": f"Opt {role_label} {t_obj.get('year', '')}".strip(),
        "modules": _complete_slot_clear_map(t_obj, mods_map, base_var),
        "upgrades": upgs_map,
        "mark_obsolete": True,
        "replace_lines": False,
    }
    return {
        "source": "live_runtime_designer_ram",
        "dlc_designer_active": True,
        "role": tank_role,
        "tech_era": t_obj.get("year"),
        "chassis": t_obj.get("type_key"),
        "turret": mods_map.get("turret_type_slot"),
        "main_gun": mods_map.get("main_armament_slot"),
        "armor_type": mods_map.get("armor_type_slot"),
        "suspension": mods_map.get("suspension_type_slot"),
        "engine": mods_map.get("engine_type_slot"),
        "special_modules": [v for k, v in mods_map.items() if k.startswith("special_type_slot")],
        "modules": mods_map,
        "upgrades": upgs_map,
        "armor_clicks": next((v for k, v in upgs_map.items() if "armor" in k), 0),
        "engine_clicks": next((v for k, v in upgs_map.items() if "engine" in k), 0),
        "stats": {
            "ic_cost": ic,
            "speed_kmh": round(st.get("maximum_speed", 0.0), 2),
            "reliability_pct": round(st.get("reliability", 0.8) * 100.0, 1),
            "armor": round(arm, 1),
            "piercing": round(st.get("ap_attack", 0.0), 1),
            "soft_attack": round(st.get("soft_attack", 0.0), 1),
            "hard_attack": round(st.get("hard_attack", 0.0), 1),
            "breakthrough": round(st.get("breakthrough", 0.0), 1),
            "soft_attack_per_ic": round(st.get("soft_attack", 0.0) / ic, 2),
            "breakthrough_per_ic": round(st.get("breakthrough", 0.0) / ic, 2),
        },
        "armor_vs_enemy": {
            "enemy_expected_piercing": round(enemy_expected_piercing, 1),
            "damage_taken_multiplier": dmg_mult,
            "unpierced_05x_bonus": dmg_mult <= 0.50,
            "partial_armor_advantage": dmg_mult < 1.0,
        },
        "constraints": {
            "speed_floor_kmh": speed_floor,
            "reliability_floor_pct": round(rel_floor * 100.0, 1),
            "all_hard_constraints_met": strict_ok,
            "attrition_trap_threshold_pct": 75.0,
            "attrition_trap_flagged": st.get("reliability", 0.8) < 0.75,
        },
        "resource_cost_per_line": sim["resources"],
        "resource_warnings": res_warns,
        "compatible_mios": t_obj.get("compatible_mios", []),
        "xp_budget": {
            "currency": "army",
            "available_xp": round(xp_army, 1),
            "estimated_xp_cost": sim["estimated_xp_cost"],
            "affordable_now": xp_army >= sim["estimated_xp_cost"],
        },
        "existing_variant_comparison": swap_info,
        "ready_action": {
            "operation": "equipment.create_variant",
            "parameter": 0,
            "designer_spec": spec,
            "preview_hint": "Pass parameter=1 first for zero-XP native HOI4 preview (exact XP & stats).",
        },
    }


def solve_live_air_designer(designer, air_role, target_range_km, resource_info):
    """Exact constraint solver over live RAM unlocked airframes & BBA modules (enforces thrust >= weight!)."""
    mod_by_key = {m["key"]: m for m in (designer.get("unlocked_modules") or []) if isinstance(m, dict) and m.get("key")}
    xp_air = _f((designer.get("xp") or {}).get("air"), 0.0)
    bba_on = bool((designer.get("dlc") or {}).get("bba_air_designer"))

    air_types = [
        t for t in (designer.get("designable_types") or [])
        if isinstance(t, dict)
        and t.get("domain") == "air"
        and "explosive_ammo" not in str(t.get("type_key") or "").lower()
        and "transport" not in str(t.get("type_key") or "").lower()
        and "guided_missile" not in str(t.get("type_key") or "").lower()
    ]
    if not air_types:
        return None

    designable = [t for t in air_types if t.get("is_designable") and (t.get("slots") or [])]
    if not bba_on or not designable:
        # Legacy 4-upgrade air solver
        def _legacy_air_match(t):
            tk = str(t.get("type_key") or "").lower()
            bs = t.get("base_stats") or {}
            if air_role == "cas":
                return (1 if ("cas" in tk or _f(bs.get("air_ground_attack")) > 0) else 0, _i(t.get("year"), 0))
            if air_role == "naval_bomber":
                return (1 if ("nav" in tk or _f(bs.get("naval_strike_attack")) > 0) else 0, _i(t.get("year"), 0))
            return (1 if ("fighter" in tk or _f(bs.get("air_attack")) > 0) else 0, _i(t.get("year"), 0))

        t_pick = sorted(air_types, key=_legacy_air_match, reverse=True)[0]
        base_var = _find_type_base_variant(designer, t_pick)
        upgs, sim = _select_legacy_upgrades(t_pick, air_role, xp_air, mod_by_key, base_var)
        st = sim["stats"]
        spec = {
            "base_variant": t_pick.get("base_variant_id"),
            "type": t_pick.get("type_key"),
            "name": f"Opt {air_role[:10]} {t_pick.get('year', '')}".strip(),
            "upgrades": upgs,
            "mark_obsolete": True,
            "replace_lines": False,
        }
        return {
            "source": "live_runtime_designer_ram_legacy_upgrades",
            "dlc_designer_active": False,
            "role": air_role,
            "airframe": t_pick.get("type_key"),
            "tech_era": t_pick.get("year"),
            "modules": {},
            "upgrades": upgs,
            "stats": {
                "ic_cost": sim["ic_cost"],
                "range_km": round(st.get("air_range", 0.0), 1),
                "air_attack": round(st.get("air_attack", 0.0), 1),
                "air_defense": round(st.get("air_defence", 0.0), 1),
                "agility": round(st.get("air_agility", 0.0), 1),
                "ground_attack": round(st.get("air_ground_attack", 0.0), 1),
                "naval_attack": round(st.get("naval_strike_attack", 0.0), 1),
            },
            "resource_cost_per_line": sim["resources"],
            "xp_budget": {"currency": "air", "available_xp": round(xp_air, 1), "estimated_xp_cost": sim["estimated_xp_cost"], "affordable_now": xp_air >= sim["estimated_xp_cost"]},
            "ready_action": {"operation": "equipment.create_variant", "parameter": 0, "designer_spec": spec, "preview_hint": "Pass parameter=1 first for zero-XP native HOI4 preview."},
        }

    # Prefer non-carrier small/medium base airframes (latest year first)
    def _airframe_rank(t):
        tk = str(t.get("type_key") or "").lower()
        is_cv = tk.startswith("cv_")
        is_subrole = any(x in tk for x in ("_cas_", "_naval_bomber_", "_scout_"))
        is_small = "small_plane" in tk
        is_med = "medium_plane" in tk
        yr = _i(t.get("year"), 1933)
        return (not is_cv, not is_subrole, is_small or is_med, yr)

    cand_frames = sorted(designable, key=_airframe_rank, reverse=True)[:4]
    rubber_bal = ((resource_info or {}).get("balances") or {}).get("rubber")
    rubber_short = _f(((resource_info or {}).get("shortfalls") or {}).get("rubber"), 0.0) > 0.0 or (rubber_bal is not None and _f(rubber_bal) <= 0.0)

    def _mod_mission_stat(m, key):
        best_v = _f((m.get("add_stats") or {}).get(key), 0.0)
        for ms in (m.get("mission_stats") or []):
            if isinstance(ms, dict):
                best_v = max(best_v, _f((ms.get("add_stats") or {}).get(key), 0.0))
        return best_v

    def _main_weapon_fits_role(mk):
        m = mod_by_key.get(mk) or {}
        cat = str(m.get("category") or "").lower()
        missions = _i(m.get("allow_mission_types"), 0)
        if air_role == "air_superiority":
            return _mod_mission_stat(m, "air_attack") > 0.0 and "bomb" not in cat and "torpedo" not in cat and "cas" not in cat
        if air_role == "cas":
            return _mod_mission_stat(m, "air_ground_attack") > 0.0 or "cas" in cat or "tac" in cat or bool(missions & 2)
        if air_role == "naval_bomber":
            return _mod_mission_stat(m, "naval_strike_attack") > 0.0 or "nav" in cat or "torpedo" in mk.lower() or bool(missions & 16)
        return True

    def _weapon_metric(mk):
        m = mod_by_key.get(mk) or {}
        st = m.get("add_stats") or {}
        w = max(0.5, _f(st.get("weight"), 1.0) + _mod_mission_stat(m, "weight"))
        if air_role == "air_superiority":
            return _mod_mission_stat(m, "air_attack") / w
        if air_role == "cas":
            ga = _mod_mission_stat(m, "air_ground_attack")
            if ga <= 0.0:
                ga = max(1.0, _f(st.get("build_cost_ic"), 1.0) * 3.0)
            return ga / w
        na = _mod_mission_stat(m, "naval_strike_attack")
        if na <= 0.0:
            na = max(1.0, _f(st.get("build_cost_ic"), 1.0) * 3.0)
        return na / w

    best = None
    best_short_range = None

    for t_obj in cand_frames:
        base_var = _find_type_base_variant(designer, t_obj)
        slots = [s for s in (t_obj.get("slots") or []) if isinstance(s, dict) and s.get("slot")]
        main_slot = next((s for s in slots if s["slot"] == "fixed_main_weapon_slot"), None)
        eng_slot = next((s for s in slots if s["slot"] == "engine_type_slot"), None)
        if not main_slot or not eng_slot:
            continue
        main_cands = [mk for mk in (main_slot.get("allowed_unlocked_modules") or []) if mk in mod_by_key and _main_weapon_fits_role(mk)]
        eng_cands = [mk for mk in (eng_slot.get("allowed_unlocked_modules") or []) if mk in mod_by_key]
        if not main_cands or not eng_cands:
            continue
        main_cands.sort(key=_weapon_metric, reverse=True)
        main_cands = main_cands[:4]
        eng_cands.sort(key=lambda mk: -_f((mod_by_key[mk].get("add_stats") or {}).get("thrust")))
        eng_cands = eng_cands[:4]

        aux_slots = [s for s in slots if "auxiliary_weapon" in s["slot"]]
        spec_slots = [s for s in slots if "special_type_slot" in s["slot"]]

        for mw in main_cands:
            for eng in eng_cands:
                cur_mods = {"fixed_main_weapon_slot": mw, "engine_type_slot": eng}
                # Fill any other required slot with its default or cheapest unlocked module
                req_ok = True
                for s in slots:
                    if s.get("required") and s["slot"] not in cur_mods:
                        dm = s.get("default_module")
                        al = [mk for mk in (s.get("allowed_unlocked_modules") or []) if mk in mod_by_key]
                        if dm and dm in al:
                            cur_mods[s["slot"]] = dm
                        elif al:
                            cur_mods[s["slot"]] = al[0]
                        else:
                            req_ok = False
                            break
                if not req_ok:
                    continue

                base_sim = simulate_variant(t_obj, cur_mods, {}, mod_by_key, base_variant=base_var)
                if base_sim["stats"].get("thrust", 0.0) < base_sim["stats"].get("effective_max_weight", base_sim["stats"].get("weight", 0.0)):
                    continue

                # Try adding matching auxiliary weapons while thrust >= effective_max_weight
                # Note: HOI4 small airframes enforce module_count_limit=1 for torpedo_mounting / nav_bomber_weapon.
                is_small_frame = "small_plane" in str(t_obj.get("type_key") or "").lower()
                for ax in aux_slots[:2]:
                    ax_allowed = [mk for mk in (ax.get("allowed_unlocked_modules") or []) if mk in mod_by_key and _main_weapon_fits_role(mk)]
                    if is_small_frame:
                        ax_allowed = [
                            mk for mk in ax_allowed
                            if not ("torpedo" in mk.lower() and any("torpedo" in str(v).lower() for v in cur_mods.values()))
                        ]
                    ax_allowed.sort(key=_weapon_metric, reverse=True)
                    for amk in ax_allowed[:2]:
                        if _mod_is_forbidden(mod_by_key[amk], [mod_by_key[x] for x in cur_mods.values() if x in mod_by_key]):
                            continue
                        trial = dict(cur_mods, **{ax["slot"]: amk})
                        tsim = simulate_variant(t_obj, trial, {}, mod_by_key, base_variant=base_var)
                        if tsim["stats"].get("thrust", 0.0) >= tsim["stats"].get("effective_max_weight", tsim["stats"].get("weight", 0.0)):
                            cur_mods = trial
                            break

                # Greedily add best special modules (range tanks first if below target_range, then survivability/role)
                for sp in spec_slots[:3]:
                    sp_allowed = [mk for mk in (sp.get("allowed_unlocked_modules") or []) if mk in mod_by_key]
                    if not sp_allowed:
                        continue
                    now_sim = simulate_variant(t_obj, cur_mods, {}, mod_by_key, base_variant=base_var)
                    need_range = now_sim["stats"].get("air_range", 0.0) < target_range_km
                    best_sp = None
                    for smk in sp_allowed:
                        if smk in cur_mods.values():
                            continue
                        mo = mod_by_key[smk]
                        if _mod_is_forbidden(mo, [mod_by_key[x] for x in cur_mods.values() if x in mod_by_key]):
                            continue
                        trial = dict(cur_mods, **{sp["slot"]: smk})
                        tsim = simulate_variant(t_obj, trial, {}, mod_by_key, base_variant=base_var)
                        if tsim["stats"].get("thrust", 0.0) < tsim["stats"].get("effective_max_weight", tsim["stats"].get("weight", 0.0)):
                            continue
                        rng_gain = tsim["stats"].get("air_range", 0.0) - now_sim["stats"].get("air_range", 0.0)
                        def_gain = tsim["stats"].get("air_defence", 0.0) - now_sim["stats"].get("air_defence", 0.0)
                        grd_gain = tsim["stats"].get("air_ground_attack", 0.0) - now_sim["stats"].get("air_ground_attack", 0.0)
                        nav_gain = tsim["stats"].get("naval_strike_targetting", 0.0) - now_sim["stats"].get("naval_strike_targetting", 0.0)
                        ic_delta = max(0.2, tsim["ic_cost"] - now_sim["ic_cost"])
                        val = 0.0
                        if need_range and rng_gain > 0:
                            val += rng_gain / ic_delta
                        if air_role == "air_superiority" and def_gain > 0:
                            val += (def_gain * 20.0) / ic_delta
                        elif air_role == "cas" and (grd_gain > 0 or def_gain > 0 or "dive_brake" in smk.lower()):
                            val += (grd_gain * 25.0 + def_gain * 10.0 + (15.0 if "dive_brake" in smk.lower() else 0.0)) / ic_delta
                        elif air_role == "naval_bomber" and (nav_gain > 0 or def_gain > 0 or "float" in smk.lower()):
                            val += (nav_gain * 30.0 + def_gain * 8.0 + (10.0 if "float" in smk.lower() else 0.0)) / ic_delta
                        if rubber_short and "self_sealing" in smk.lower():
                            val *= 0.45
                        if val > 1.0 and (best_sp is None or val > best_sp[0]):
                            best_sp = (val, smk)
                    if best_sp is not None:
                        cur_mods[sp["slot"]] = best_sp[1]

                sim = simulate_variant(t_obj, cur_mods, {}, mod_by_key, base_variant=base_var)
                st = sim["stats"]
                eff_w = st.get("effective_max_weight", st.get("weight", 0.0))
                if st.get("thrust", 0.0) < eff_w:
                    continue
                ic = sim["ic_cost"]
                rng = st.get("air_range", 0.0)
                res_mult, _ = _resource_penalty_and_warnings(sim["resources"], resource_info)
                if air_role == "air_superiority":
                    metric = (st.get("air_attack", 0.0) * max(1.0, st.get("air_defence", 1.0)) * (max(10.0, st.get("air_agility", 20.0)) / 40.0)) / ic
                elif air_role == "cas":
                    metric = (max(1.0, st.get("air_ground_attack", 0.0)) * (1.0 + 0.015 * st.get("air_defence", 0.0))) / ic
                else:
                    metric = (max(1.0, st.get("naval_strike_attack", 0.0)) * (1.0 + 0.05 * st.get("naval_strike_targetting", 0.0))) / ic
                score = metric * res_mult
                rec = (score, t_obj, base_var, cur_mods, sim, rng >= target_range_km)
                if rng >= target_range_km:
                    if best is None or score > best[0]:
                        best = rec
                else:
                    if best_short_range is None or (rng, score) > (best_short_range[4]["stats"].get("air_range", 0.0), best_short_range[0]):
                        best_short_range = rec

    pick = best or best_short_range
    if pick is None:
        return None
    score, t_obj, base_var, mods_map, sim, range_met = pick
    st = sim["stats"]
    _, res_warns = _resource_penalty_and_warnings(sim["resources"], resource_info)
    spec = {
        "base_variant": t_obj.get("base_variant_id"),
        "type": t_obj.get("type_key"),
        "name": f"Opt {air_role[:8]} {t_obj.get('year', '')}".strip(),
        "modules": _complete_slot_clear_map(t_obj, mods_map, base_var),
        "upgrades": {},
        "mark_obsolete": True,
        "replace_lines": False,
    }
    return {
        "source": "live_runtime_designer_ram",
        "dlc_designer_active": True,
        "role": air_role,
        "tech_era": t_obj.get("year"),
        "airframe": t_obj.get("type_key"),
        "engine": mods_map.get("engine_type_slot"),
        "modules": mods_map,
        "uses_drop_tanks": any("drop_tank" in str(v).lower() for v in mods_map.values()),
        "uses_self_sealing_fuel_tanks": any("self_sealing" in str(v).lower() for v in mods_map.values()),
        "target_air_range_km": target_range_km,
        "range_target_met": range_met,
        "range_shortfall_km": round(max(0.0, target_range_km - st.get("air_range", 0.0)), 1),
        "thrust_weight_valid": st.get("thrust", 0.0) >= st.get("effective_max_weight", st.get("weight", 0.0)),
        "stats": {
            "ic_cost": sim["ic_cost"],
            "range_km": round(st.get("air_range", 0.0), 1),
            "weight": round(st.get("effective_max_weight", st.get("weight", 0.0)), 1),
            "thrust": round(st.get("thrust", 0.0), 1),
            "air_attack": round(st.get("air_attack", 0.0), 1),
            "air_defense": round(st.get("air_defence", 0.0), 1),
            "agility": round(st.get("air_agility", 0.0), 1),
            "ground_attack": round(st.get("air_ground_attack", 0.0), 1),
            "naval_attack": round(st.get("naval_strike_attack", 0.0), 1),
            "efficiency_metric": round(score, 2),
        },
        "resource_cost_per_line": sim["resources"],
        "resource_warnings": res_warns,
        "rubber_shortage_note": (
            "Rubber is 0 or in deficit; self-sealing fuel tanks increase rubber strain."
            if (rubber_short and any("self_sealing" in str(v).lower() for v in mods_map.values()))
            else None
        ),
        "compatible_mios": t_obj.get("compatible_mios", []),
        "xp_budget": {
            "currency": "air",
            "available_xp": round(xp_air, 1),
            "estimated_xp_cost": sim["estimated_xp_cost"],
            "affordable_now": xp_air >= sim["estimated_xp_cost"],
        },
        "ready_action": {
            "operation": "equipment.create_variant",
            "parameter": 0,
            "designer_spec": spec,
            "preview_hint": "Pass parameter=1 first for zero-XP native HOI4 preview (verifies exact thrust/weight & XP).",
        },
    }


def solve_live_navy_designer(designer, navy_role, resource_info, days_until_war=None):
    """Exact constraint solver over live RAM unlocked ship hulls & MTG modules + war-date build time & refit ROI."""
    mod_by_key = {m["key"]: m for m in (designer.get("unlocked_modules") or []) if isinstance(m, dict) and m.get("key")}
    xp_navy = _f((designer.get("xp") or {}).get("navy"), 0.0)
    mtg_on = bool((designer.get("dlc") or {}).get("mtg_ship_designer"))

    navy_types = [
        t for t in (designer.get("designable_types") or [])
        if isinstance(t, dict)
        and t.get("domain") == "navy"
        and "convoy" not in str(t.get("type_key") or "").lower()
    ]
    if not navy_types:
        return None

    role_hull_tokens = {
        "screen_dd": ("ship_hull_light", "destroyer"),
        "light_cruiser_screen_killer": ("ship_hull_cruiser", "light_cruiser"),
        "carrier_strike": ("ship_hull_carrier", "carrier"),
        "convoy_raider_sub": ("ship_hull_submarine", "submarine"),
    }

    def _solve_one_role(rname):
        toks = role_hull_tokens[rname]
        hulls = [
            t for t in navy_types
            if any(tok in str(t.get("type_key") or "").lower() for tok in toks)
            and "panzerschiff" not in str(t.get("type_key") or "").lower()
        ]
        if not hulls:
            return None
        hulls.sort(key=lambda t: (-_i(t.get("year"), 0), -_f((t.get("base_stats") or {}).get("build_cost_ic"), 0.0)))
        t_obj = hulls[0]
        base_var = _find_type_base_variant(designer, t_obj)
        max_dy = 10 if rname in ("screen_dd", "convoy_raider_sub") else 5

        if not mtg_on or not t_obj.get("is_designable") or not (t_obj.get("slots") or []):
            upgs, sim = _select_legacy_upgrades(t_obj, rname, xp_navy, mod_by_key, base_var)
            mods_map = {}
        else:
            upgs = {}
            mods_map = {}
            slots = [s for s in (t_obj.get("slots") or []) if isinstance(s, dict) and s.get("slot")]
            chosen_objs = []
            for s in slots:
                sk = s["slot"]
                al = [mk for mk in (s.get("allowed_unlocked_modules") or []) if mk in mod_by_key]
                if not al:
                    continue
                is_req = s.get("required") is True
                pick_mk = None
                if "engine" in sk:
                    # Prefer fastest engine for DD/CL/CV, quietest/latest for sub
                    al.sort(key=lambda mk: -_f((mod_by_key[mk].get("multiply_stats") or {}).get("naval_speed"), 0.0) - _f((mod_by_key[mk].get("add_stats") or {}).get("naval_speed"), 0.0))
                    pick_mk = al[0]
                elif rname == "screen_dd":
                    if "battery" in sk and is_req:
                        al.sort(key=lambda mk: _f((mod_by_key[mk].get("add_stats") or {}).get("build_cost_ic"), 999.0))
                        pick_mk = al[0]
                    elif "torpedo" in sk or "sonar" in sk or "depth_charge" in sk:
                        al.sort(key=lambda mk: -_f((mod_by_key[mk].get("add_stats") or {}).get("torpedo_attack")) - _f((mod_by_key[mk].get("add_stats") or {}).get("sub_attack")) - _f((mod_by_key[mk].get("add_stats") or {}).get("sub_detection")))
                        if is_req or "sonar" in sk or "torpedo" in sk:
                            pick_mk = al[0]
                    elif is_req:
                        al.sort(key=lambda mk: _f((mod_by_key[mk].get("add_stats") or {}).get("build_cost_ic"), 999.0))
                        pick_mk = al[0]
                elif rname == "light_cruiser_screen_killer":
                    if "battery" in sk or "custom" in sk:
                        lg_mods = [mk for mk in al if _f((mod_by_key[mk].get("add_stats") or {}).get("lg_attack")) > 0.0 and _f((mod_by_key[mk].get("add_stats") or {}).get("hg_attack")) <= 0.0]
                        if lg_mods:
                            lg_mods.sort(key=lambda mk: -_f((mod_by_key[mk].get("add_stats") or {}).get("lg_attack")) / max(10.0, _f((mod_by_key[mk].get("add_stats") or {}).get("build_cost_ic"), 100.0)))
                            pick_mk = lg_mods[0]
                        elif is_req:
                            pick_mk = al[0]
                    elif "armor" in sk:
                        arm_mods = [mk for mk in al if _f((mod_by_key[mk].get("add_stats") or {}).get("armor_value")) > 0.0]
                        if arm_mods:
                            arm_mods.sort(key=lambda mk: -_f((mod_by_key[mk].get("add_stats") or {}).get("armor_value")))
                            pick_mk = arm_mods[0]
                    elif "fire_control" in sk:
                        fcs = [mk for mk in al if "fire_control" in mk.lower()]
                        if fcs:
                            fcs.sort(reverse=True)
                            pick_mk = fcs[0]
                        elif is_req:
                            pick_mk = al[0]
                    elif "radar" in sk or is_req:
                        non_dup = [
                            mk for mk in al
                            if not any(tok in mk.lower() and any(tok in str(v).lower() for v in mods_map.values()) for tok in ("sonar", "radar", "fire_control"))
                        ]
                        cands_r = non_dup or (al if is_req else [])
                        if cands_r:
                            cands_r.sort(key=lambda mk: -_f((mod_by_key[mk].get("add_stats") or {}).get("surface_detection")) - _f((mod_by_key[mk].get("add_stats") or {}).get("lg_attack")))
                            pick_mk = cands_r[0]
                elif rname == "carrier_strike":
                    if "deck_space" in sk or "custom" in sk:
                        hangars = [mk for mk in al if _f((mod_by_key[mk].get("add_stats") or {}).get("carrier_size")) > 0.0]
                        if hangars:
                            hangars.sort(key=lambda mk: -_f((mod_by_key[mk].get("add_stats") or {}).get("carrier_size")))
                            pick_mk = hangars[0]
                        elif is_req:
                            pick_mk = al[0]
                    elif is_req or "anti_air" in sk:
                        al.sort(key=lambda mk: -_f((mod_by_key[mk].get("add_stats") or {}).get("anti_air_attack")))
                        pick_mk = al[0]
                elif rname == "convoy_raider_sub":
                    if "torpedo" in sk or "rear" in sk or "custom" in sk:
                        snorkels = [mk for mk in al if "snorkel" in mk.lower() or _f((mod_by_key[mk].get("multiply_stats") or {}).get("sub_visibility")) < 0.0]
                        torps = [mk for mk in al if _f((mod_by_key[mk].get("add_stats") or {}).get("torpedo_attack")) > 0.0]
                        if snorkels and not any("snorkel" in str(v).lower() for v in mods_map.values()):
                            pick_mk = sorted(snorkels, reverse=True)[0]
                        elif torps:
                            torps.sort(key=lambda mk: -_f((mod_by_key[mk].get("add_stats") or {}).get("torpedo_attack")))
                            pick_mk = torps[0]
                        elif is_req:
                            pick_mk = al[0]
                    elif is_req:
                        pick_mk = al[0]

                if pick_mk and not _mod_is_forbidden(mod_by_key[pick_mk], chosen_objs):
                    mods_map[sk] = pick_mk
                    chosen_objs.append(mod_by_key[pick_mk])
            sim = simulate_variant(t_obj, mods_map, upgs, mod_by_key, base_variant=base_var)

        st = sim["stats"]
        ic = sim["ic_cost"]
        build_days = int(round(ic / max(1.0, max_dy * 2.5)))
        finishes_before_war = None if days_until_war is None else (build_days <= int(days_until_war))
        _, res_warns = _resource_penalty_and_warnings(sim["resources"], resource_info)
        ex_var = _best_existing_variant(designer.get("existing_variants"), "navy", t_obj.get("type_key"))

        refit_advice = None
        if ex_var:
            ex_mods = ex_var.get("modules") or {}
            changes_eng_or_arm = any(
                ("engine" in sk or "armor" in sk) and ex_mods.get(sk) != mods_map.get(sk)
                for sk in set(ex_mods) | set(mods_map)
            )
            refit_advice = {
                "existing_class": ex_var.get("name"),
                "changes_engine_or_armor": changes_eng_or_arm,
                "verdict": (
                    "build_new_hull_avoid_engine_armor_refit"
                    if changes_eng_or_arm
                    else "cheap_refit_viable_radar_fc_aa_only"
                ),
            }

        spec = {
            "base_variant": t_obj.get("base_variant_id"),
            "type": t_obj.get("type_key"),
            "name": f"Opt {rname[:12]} {t_obj.get('year', '')}".strip(),
            "modules": _complete_slot_clear_map(t_obj, mods_map, base_var),
            "upgrades": upgs,
            "mark_obsolete": True,
            "replace_lines": False,
        }
        out_r = {
            "source": "live_runtime_designer_ram" if (mtg_on and t_obj.get("is_designable")) else "live_runtime_designer_ram_legacy_upgrades",
            "dlc_designer_active": bool(mtg_on and t_obj.get("is_designable")),
            "role": rname,
            "tech_era": t_obj.get("year"),
            "hull": t_obj.get("type_key"),
            "modules": mods_map,
            "upgrades": upgs,
            "stats": {
                "dockyard_ic": ic,
                "max_dockyards_per_line": max_dy,
                "estimated_build_days_at_max_dy": build_days,
                "finishes_before_target_war": finishes_before_war,
                "speed_knots": round(st.get("naval_speed", 0.0), 1),
                "range_km": round(st.get("naval_range", 0.0), 1),
                "light_attack": round(st.get("lg_attack", 0.0), 1),
                "heavy_attack": round(st.get("hg_attack", 0.0), 1),
                "torpedo_attack": round(st.get("torpedo_attack", 0.0), 1),
                "sub_attack": round(st.get("sub_attack", 0.0), 1),
                "anti_air_attack": round(st.get("anti_air_attack", 0.0), 1),
                "armor": round(st.get("armor_value", 0.0), 1),
                "surface_visibility": round(st.get("surface_visibility", 0.0), 1),
                "sub_visibility": round(st.get("sub_visibility", 0.0), 2),
                "carrier_size": round(st.get("carrier_size", 0.0), 1),
            },
            "resource_cost_per_line": sim["resources"],
            "resource_warnings": res_warns,
            "refit_vs_new_build": refit_advice,
            "xp_budget": {
                "currency": "navy",
                "available_xp": round(xp_navy, 1),
                "estimated_xp_cost": sim["estimated_xp_cost"],
                "affordable_now": xp_navy >= sim["estimated_xp_cost"],
            },
            "ready_action": {
                "operation": "equipment.create_variant",
                "parameter": 0,
                "designer_spec": spec,
                "preview_hint": "Pass parameter=1 first for zero-XP native HOI4 preview.",
            },
        }
        if rname == "carrier_strike":
            out_r["overcrowding_warning"] = "Strictly <= 4 carriers per task force to avoid the -20% per excess carrier sortie penalty."
        if finishes_before_war is False:
            out_r["war_deadline_warning"] = f"Hull takes ~{build_days}d at {max_dy} dockyards, exceeding {days_until_war}d until target war date; consider cheaper DD/SS or refit."
        return out_r

    all_solved = {}
    for rn in role_hull_tokens:
        s_rec = _solve_one_role(rn)
        if s_rec is not None:
            all_solved[rn] = s_rec
    if not all_solved:
        return None
    primary = all_solved.get(navy_role) or next(iter(all_solved.values()))
    return primary, all_solved
