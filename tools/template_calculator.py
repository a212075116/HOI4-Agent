"""Runtime-driven division template evaluator and step-by-step upgrade calculator.

Consumes live `CDivisionDesignerModel` combat statistics (`combat_stats` on each
country template and `runtime_stats` on each unlocked `sub_unit_catalog` entry)
published by `military.observe` -- automatically reflecting current technologies,
doctrines, spirits, and MIOs without static tables or game mutation.
"""

try:
    import hoi4_defines
except ImportError:
    from . import hoi4_defines

ROLES = ("infantry_hold", "infantry_push", "armor_spearhead", "garrison")

_STAT_KEYS = (
    "combat_width",
    "max_organization",
    "max_strength",
    "soft_attack",
    "hard_attack",
    "defense",
    "breakthrough",
    "armor_value",
    "ap_attack",
    "hardness",
    "default_morale",
    "suppression",
    "weight",
    "supply_consumption",
    "fuel_consumption",
    "reliability_factor",
    "initiative",
    "entrenchment",
    "recon",
    "maximum_speed",
    "ic_cost",
)


_STAT_ALIASES = {
    "max_organization": ("max_organization", "max_org"),
    "armor_value": ("armor_value", "armor"),
    "ap_attack": ("ap_attack", "piercing"),
    "ic_cost": ("ic_cost", "build_cost_ic"),
    "training_time_days": ("training_time_days", "training_time"),
}

_ALL_DECODE_KEYS = (
    "combat_width",
    "max_organization",
    "max_strength",
    "default_morale",
    "soft_attack",
    "hard_attack",
    "air_attack",
    "defense",
    "breakthrough",
    "armor_value",
    "ap_attack",
    "hardness",
    "maximum_speed",
    "entrenchment",
    "recon",
    "initiative",
    "suppression",
    "supply_consumption",
    "fuel_consumption",
    "fuel_capacity",
    "reliability",
    "casualty_trickleback",
    "weight",
    "ic_cost",
)


def _as_float(val):
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _decode_stats(raw_obj):
    if not isinstance(raw_obj, dict):
        return None
    if raw_obj.get("available") is False:
        return None
    has_payload = raw_obj.get("available") is True or any(
        k in raw_obj
        for k in (
            "combat_width",
            "combat_width_raw",
            "max_org",
            "max_organization",
            "max_organization_raw",
            "soft_attack",
            "soft_attack_raw",
            "build_cost_ic",
            "ic_cost",
            "ic_cost_raw",
        )
    )
    if not has_payload:
        return None
    scale = _as_float(raw_obj.get("scale")) or 1000.0
    keys = list(dict.fromkeys((*_STAT_KEYS, *_ALL_DECODE_KEYS)))
    out = {}
    for k in keys:
        prec = 4 if k in ("hardness", "reliability", "casualty_trickleback") else 2
        for alias in _STAT_ALIASES.get(k, (k,)):
            rv = _as_float(raw_obj.get(alias + "_raw"))
            if rv is not None:
                out[k] = round(rv / scale, prec)
                break
            dv = _as_float(raw_obj.get(alias))
            if dv is not None:
                out[k] = round(dv, prec)
                break
    for ik in ("manpower", "training_time_days", "sub_unit_count"):
        iv = _as_float(raw_obj.get(ik))
        if iv is not None:
            out[ik] = int(round(iv))
    return out or None


def _add_eq_aliases(ready, eq_key):
    if not isinstance(eq_key, str) or not eq_key:
        return
    ready.add(eq_key)
    # Strip trailing tier number (e.g. infantry_equipment_1 -> infantry_equipment)
    parts = eq_key.rsplit("_", 1)
    if len(parts) == 2 and parts[1].isdigit():
        stem = parts[0]
        ready.add(stem)
        if stem.endswith("_chassis"):
            base = stem[:-8]
            ready.add(base + "_equipment")


def _available_equipment_keys(state):
    ready = set()
    st = state if isinstance(state, dict) else {}
    inv = st.get("inventory") or {}
    for e in (inv.get("entries") or []):
        if isinstance(e, dict) and e.get("equipment"):
            qty = _as_float(e.get("quantity"))
            amt = _as_float(e.get("amount_raw"))
            if (qty is not None and qty > 0.0) or (amt is not None and amt > 0.0):
                _add_eq_aliases(ready, e["equipment"])
    prd = st.get("production") or {}
    for ln in (prd.get("lines") or []):
        if isinstance(ln, dict) and ln.get("equipment"):
            req = _as_float(ln.get("requested_factories"))
            if req is not None and req > 0.0:
                _add_eq_aliases(ready, ln["equipment"])
    mil = st.get("military") if isinstance(st.get("military"), dict) else {}
    trn = mil.get("training") if isinstance(mil.get("training"), dict) else (st.get("training") or {})
    if isinstance(trn, dict):
        for s in (trn.get("sub_unit_catalog") or []):
            if not isinstance(s, dict):
                continue
            for eq in (s.get("equipment") or []):
                if isinstance(eq, dict) and eq.get("equipment"):
                    stk = _as_float(eq.get("available_stock_raw"))
                    if stk is not None and stk > 0.0:
                        _add_eq_aliases(ready, eq["equipment"])
    return ready


def _pack_template_param(tmpl_idx, grid_kind, x, y):
    return ((int(tmpl_idx) & 0xff) << 16) | ((int(grid_kind) & 0xf) << 12) | ((int(x) & 0xf) << 4) | (int(y) & 0xf)


def _role_score(role, stats, reg_counts, sup_keys):
    if not stats:
        return 0.0
    w = float(stats.get("combat_width") or 0.0)
    org = float(stats.get("max_organization") or 0.0)
    sa = float(stats.get("soft_attack") or 0.0)
    ha = float(stats.get("hard_attack") or 0.0)
    dfn = float(stats.get("defense") or 0.0)
    brk = float(stats.get("breakthrough") or 0.0)
    arm = float(stats.get("armor_value") or 0.0)
    spd = float(stats.get("maximum_speed") or 0.0)
    sup_val = float(stats.get("suppression") or 0.0)
    ic = max(100.0, float(stats.get("ic_cost") or 500.0))

    if role == "infantry_hold":
        width_pen = abs(w - 18.0) * 6.0 if w < 16.0 or w > 22.0 else abs(w - 18.0) * 1.5
        org_pen = max(0.0, 45.0 - org) * 4.0
        has_armor = any("armor" in k or "tank" in k for k in reg_counts)
        if has_armor:
            return -999.0
        return round((dfn * 1.2 + sa * 1.5 + org * 1.8) - width_pen - org_pen - ic * 0.03 + len(sup_keys) * 8.0, 2)

    if role == "infantry_push":
        has_armor = any("armor" in k or "tank" in k for k in reg_counts)
        if has_armor:
            return -500.0
        width_pen = abs(w - 24.0) * 4.0 if w < 18.0 or w > 30.0 else abs(w - 24.0) * 1.2
        org_pen = max(0.0, 38.0 - org) * 4.0
        return round((sa * 2.6 + brk * 1.8 + dfn * 0.6 + ha * 0.8) - width_pen - org_pen - ic * 0.015, 2)

    if role == "armor_spearhead":
        has_armor = any("armor" in k or "tank" in k for k in reg_counts)
        if not has_armor:
            return -999.0
        width_pen = abs(w - 24.0) * 4.0 if w < 18.0 or w > 32.0 else abs(w - 24.0) * 1.2
        org_pen = max(0.0, 30.0 - org) * 8.0
        return round((brk * 2.2 + sa * 1.8 + ha * 2.0 + arm * 2.5 + spd * 6.0) - width_pen - org_pen, 2)

    if role == "garrison":
        has_armor = any("armor" in k or "tank" in k for k in reg_counts)
        if has_armor:
            return -999.0
        return round((sup_val * 25.0) / max(0.2, ic / 250.0) - w * 0.5, 2)

    return 0.0


def _pick_support_candidates(role, catalog_by_key, existing_sup_keys):
    if role == "infantry_hold":
        prefs = ("engineer", "artillery", "anti_air", "recon", "Anti_tank", "anti_tank")
    elif role == "infantry_push":
        prefs = ("engineer", "artillery", "anti_air", "logistics_company", "recon", "signal_company")
    elif role == "armor_spearhead":
        prefs = ("engineer", "mot_recon", "armored_car_recon", "light_tank_recon", "recon", "logistics_company", "maintenance_company", "artillery", "anti_air")
    else:
        prefs = ("military_police",)
    out = []
    for k in prefs:
        if k in existing_sup_keys:
            continue
        item = catalog_by_key.get(k)
        if item and item.get("is_support"):
            out.append(item)
    return out


def _build_upgrade_steps(tmpl, role, stats, catalog, ready_eq, army_xp):
    comp = tmpl.get("composition") if isinstance(tmpl.get("composition"), dict) else {}
    if comp.get("available") is not True:
        return []
    reg_grid = comp.get("regiments") or {}
    sup_grid = comp.get("support") or {}
    reg_cells = [dict(c) for c in (reg_grid.get("cells") or []) if isinstance(c, dict)]
    sup_cells = [dict(c) for c in (sup_grid.get("cells") or []) if isinstance(c, dict)]
    reg_w = int(reg_grid.get("width") or 5)
    reg_h = int(reg_grid.get("height") or 5)
    sup_h = int(sup_grid.get("height") or 5)

    cat_by_id = {s.get("id"): s for s in catalog if isinstance(s, dict) and s.get("id") is not None}
    usable = [
        s for s in catalog
        if isinstance(s, dict) and s.get("unlocked") is True and s.get("can_design") is True and s.get("can_train", True)
    ]
    by_key = {s.get("key"): s for s in usable if s.get("key")}

    tmpl_idx = tmpl.get("index")
    steps = []
    xp_left = float(army_xp or 0.0)

    def _eq_status(sub_item):
        missing = []
        for e in (sub_item.get("equipment") or []):
            if isinstance(e, dict) and e.get("equipment"):
                eq_k = e["equipment"]
                stk = _as_float(e.get("available_stock_raw"))
                if stk is not None and stk > 0.0:
                    continue
                if ready_eq and eq_k not in ready_eq:
                    missing.append(eq_k)
            elif isinstance(e, str) and e:
                if ready_eq and e not in ready_eq:
                    missing.append(e)
        return len(missing) == 0, missing

    # 1. Support companies first for combat roles (high efficiency per width).
    existing_sup = {c.get("key") for c in sup_cells if c.get("key")}
    used_sup_y = {int(c.get("y", 0)) for c in sup_cells}
    free_sup_ys = [y for y in range(sup_h) if y not in used_sup_y]
    for sup_item in _pick_support_candidates(role, by_key, existing_sup):
        if not free_sup_ys or len(steps) >= 4:
            break
        cost_xp = 10.0
        eq_ok, missing_eq = _eq_status(sup_item)
        y = free_sup_ys.pop(0)
        rstats = _decode_stats(sup_item.get("runtime_stats")) or {}
        affordable = xp_left >= cost_xp
        if affordable:
            xp_left -= cost_xp
        steps.append({
            "operation": "military.template_update",
            "parameter": _pack_template_param(tmpl_idx, 1, 0, y),
            "secondary": sup_item["id"],
            "grid": "support",
            "cell": [0, y],
            "sub_unit_key": sup_item["key"],
            "est_xp_cost": cost_xp,
            "affordable_now": affordable,
            "equipment_ready": eq_ok,
            **({"needs_production_line": missing_eq} if missing_eq else {}),
            "unit_runtime_stats": {
                k: rstats[k] for k in ("soft_attack", "hard_attack", "defense", "breakthrough", "entrenchment", "recon", "suppression", "ic_cost")
                if k in rstats and rstats[k]
            },
        })

    # 2. Combat regiment additions toward target width / org balance.
    cols = {x: [] for x in range(reg_w)}
    col_cats = {}
    for c in reg_cells:
        cx = int(c.get("x", 0))
        cy = int(c.get("y", 0))
        if cx in cols:
            cols[cx].append(cy)
            s_obj = cat_by_id.get(c.get("definition_id"))
            if s_obj and cx not in col_cats:
                col_cats[cx] = s_obj.get("category")
    existing_cats = set(col_cats.values())

    cur_width = float((stats or {}).get("combat_width") or len(reg_cells) * 2.0)
    cur_org = float((stats or {}).get("max_organization") or 40.0)

    desired_battalions = []
    if role == "infantry_hold":
        inf = by_key.get("infantry")
        while inf and cur_width < 18.0 and len(desired_battalions) < 3:
            desired_battalions.append(inf)
            w_add = float((_decode_stats(inf.get("runtime_stats")) or {}).get("combat_width") or 2.0)
            cur_width += max(1.0, w_add)
    elif role == "infantry_push":
        inf = by_key.get("infantry")
        art = by_key.get("artillery_brigade")
        while inf and cur_width < 18.0 and len(desired_battalions) < 2:
            desired_battalions.append(inf)
            cur_width += 2.0
        if art and cur_width <= 24.0:
            desired_battalions.append(art)
            cur_width += 3.0
    elif role == "armor_spearhead":
        tank = by_key.get("medium_armor") or by_key.get("light_armor")
        mobile = by_key.get("mechanized") or by_key.get("motorized")
        if cur_org < 30.0 and mobile:
            desired_battalions.extend([mobile, mobile])
        elif tank and cur_width < 22.0:
            desired_battalions.append(tank)
            if mobile:
                desired_battalions.append(mobile)
    elif role == "garrison":
        cav = by_key.get("cavalry") or by_key.get("infantry")
        if cav and cur_width < 8.0:
            desired_battalions.append(cav)

    for bat in desired_battalions:
        if len(steps) >= 6:
            break
        bcat = bat.get("category")
        placed = None
        cost_xp = 5.0
        # Prefer appending to an existing column of matching category.
        for cx in range(reg_w):
            if col_cats.get(cx) == bcat and len(cols[cx]) < reg_h:
                cy = next(y for y in range(reg_h) if y not in cols[cx])
                placed = (cx, cy)
                cols[cx].append(cy)
                break
        if placed is None:
            for cx in range(reg_w):
                if not cols[cx]:
                    placed = (cx, 0)
                    cols[cx].append(0)
                    col_cats[cx] = bcat
                    if bcat not in existing_cats:
                        cost_xp = 25.0
                        existing_cats.add(bcat)
                    break
        if placed is None:
            continue
        eq_ok, missing_eq = _eq_status(bat)
        rstats = _decode_stats(bat.get("runtime_stats")) or {}
        affordable = xp_left >= cost_xp
        if affordable:
            xp_left -= cost_xp
        steps.append({
            "operation": "military.template_update",
            "parameter": _pack_template_param(tmpl_idx, 0, placed[0], placed[1]),
            "secondary": bat["id"],
            "grid": "regiments",
            "cell": [placed[0], placed[1]],
            "sub_unit_key": bat["key"],
            "est_xp_cost": cost_xp,
            "affordable_now": affordable,
            "equipment_ready": eq_ok,
            **({"needs_production_line": missing_eq} if missing_eq else {}),
            "unit_runtime_stats": {
                k: rstats[k] for k in ("combat_width", "max_organization", "soft_attack", "hard_attack", "defense", "breakthrough", "armor_value", "ic_cost")
                if k in rstats and rstats[k]
            },
        })
    return steps


def evaluate_templates(state, *, role=None):
    """Evaluate current country division templates and compute runtime-optimal upgrade steps."""
    mil = (state or {}).get("military") or {}
    trn = mil.get("training") if isinstance(mil.get("training"), dict) else {}
    if not trn or trn.get("available") is False:
        return {"available": False, "reason": "TRAINING_DOMAIN_UNAVAILABLE"}

    xp_scale = float(trn.get("army_xp_scale") or 100000.0)
    army_xp = round(float(trn.get("army_xp_raw") or 0) / xp_scale, 2)
    catalog = trn.get("sub_unit_catalog") or []
    ready_eq = _available_equipment_keys(state)
    raw_templates = [t for t in (trn.get("templates") or []) if isinstance(t, dict)]

    evaluated = []
    runtime_stats_present = False
    for t in raw_templates:
        stats = _decode_stats(t.get("combat_stats"))
        if stats:
            runtime_stats_present = True
        comp = t.get("composition") if isinstance(t.get("composition"), dict) else {}
        reg_counts = {}
        sup_keys = []
        if comp.get("available") is True:
            for c in ((comp.get("regiments") or {}).get("cells") or []):
                if isinstance(c, dict) and c.get("key"):
                    reg_counts[c["key"]] = reg_counts.get(c["key"], 0) + 1
            sup_keys = [
                c["key"] for c in ((comp.get("support") or {}).get("cells") or [])
                if isinstance(c, dict) and c.get("key")
            ]
        scores = {r: _role_score(r, stats, reg_counts, sup_keys) for r in ROLES}
        evaluated.append({
            "index": t.get("index"),
            "name": t.get("name"),
            "can_train": bool(t.get("native_queue_condition")),
            "manpower": t.get("required_manpower"),
            "regiments": reg_counts,
            "support": sup_keys,
            "combat_stats": stats,
            "role_scores": scores,
        })

    wanted_roles = [role] if role in ROLES else list(ROLES)
    recommendations = {}
    for r in wanted_roles:
        candidates = [e for e in evaluated if e["role_scores"].get(r, -999) > -900]
        if not candidates and evaluated:
            candidates = evaluated
        if not candidates:
            continue
        best = max(candidates, key=lambda e: e["role_scores"].get(r, -999))
        raw_t = next((t for t in raw_templates if t.get("index") == best["index"]), None)
        steps = _build_upgrade_steps(raw_t, r, best["combat_stats"], catalog, ready_eq, army_xp) if raw_t else []
        recommendations[r] = {
            "base_template_index": best["index"],
            "base_template_name": best["name"],
            "current_stats": best["combat_stats"],
            "score": best["role_scores"].get(r),
            "recommended_updates": steps,
        }

    unlocked_sub_units = []
    for s in catalog:
        if not (isinstance(s, dict) and s.get("unlocked") and s.get("can_design") and s.get("can_train", True)):
            continue
        rs = _decode_stats(s.get("runtime_stats"))
        unlocked_sub_units.append({
            "id": s.get("id"),
            "key": s.get("key"),
            "is_support": bool(s.get("is_support")),
            "category": s.get("category"),
            "equipment": [e.get("equipment") for e in (s.get("equipment") or []) if isinstance(e, dict) and e.get("equipment")],
            "runtime_stats": rs,
        })

    return {
        "available": True,
        "source": "native_CDivisionDesignerModel_runtime_stats" if runtime_stats_present else "template_composition_only",
        "army_xp": army_xp,
        "template_edit_available": bool(trn.get("template_edit_available")),
        "templates": evaluated,
        "role_recommendations": recommendations,
        "unlocked_sub_units": unlocked_sub_units,
    }


_MIXED_TERRAIN_WEIGHTS = (
    ("plains", 0.35),
    ("forest", 0.25),
    ("hills", 0.25),
    ("mountain", 0.15),
)

_DIRECTION_WEIGHTS = (
    (1, 0.50),
    (2, 0.35),
    (3, 0.15),
)

_ADDITIVE_STAT_KEYS = (
    "combat_width",
    "max_strength",
    "soft_attack",
    "hard_attack",
    "air_attack",
    "defense",
    "breakthrough",
    "entrenchment",
    "recon",
    "initiative",
    "suppression",
    "supply_consumption",
    "fuel_consumption",
    "weight",
    "ic_cost",
    "manpower",
)


def _resolve_terrain_weights(terrain, defines_bundle):
    """Resolve terrain string ('mixed' or single terrain name) into normalized weights."""
    raw = str(terrain or "mixed").strip().lower()
    tmap = defines_bundle.get("terrain") or {}
    if raw == "mixed":
        return _MIXED_TERRAIN_WEIGHTS, "mixed", None
    if raw in tmap:
        return ((raw, 1.0),), raw, None
    return _MIXED_TERRAIN_WEIGHTS, "mixed", f"unknown terrain '{raw}', fell back to 'mixed'"


def _compute_width_metrics(div_width, terrain_weights, defines_bundle):
    """Compute weighted combat-width efficiency across 1/2/3 attack directions."""
    w = float(div_width or 0.0)
    if w <= 0.0:
        return {
            "width_efficiency": 0.0,
            "avg_over_width_penalty": 0.0,
            "by_directions": {},
        }
    total_eff = 0.0
    total_pen = 0.0
    by_dir = {}
    for dirs, d_wt in _DIRECTION_WEIGHTS:
        dir_eff = 0.0
        dir_pen = 0.0
        sample_fits = {}
        for t_name, t_wt in terrain_weights:
            pack = hoi4_defines.combat_width_packing(
                w, t_name, directions=dirs, defines_bundle=defines_bundle
            )
            wt = d_wt * t_wt
            total_eff += pack["effective_utilization"] * wt
            total_pen += pack["over_width_penalty"] * wt
            dir_eff += pack["effective_utilization"] * t_wt
            dir_pen += pack["over_width_penalty"] * t_wt
            sample_fits[t_name] = {
                "battle_width": pack["battle_width"],
                "divisions_fit": pack["divisions_fit"],
                "over_width_penalty": pack["over_width_penalty"],
                "effective_utilization": pack["effective_utilization"],
            }
        by_dir[f"{dirs}_dir"] = {
            "weight": d_wt,
            "effective_utilization": round(dir_eff, 4),
            "over_width_penalty": round(dir_pen, 4),
            "terrains": sample_fits,
        }
    return {
        "width_efficiency": round(total_eff, 4),
        "avg_over_width_penalty": round(total_pen, 4),
        "by_directions": by_dir,
    }


def _effective_per_width_stats(stats, width_efficiency):
    """Compute effective soft_attack, defense, and breakthrough per combat width."""
    w = float((stats or {}).get("combat_width") or 0.0)
    if w <= 0.0 or width_efficiency <= 0.0:
        return {"soft_attack": 0.0, "defense": 0.0, "breakthrough": 0.0}
    sa = float(stats.get("soft_attack") or 0.0)
    dfn = float(stats.get("defense") or 0.0)
    brk = float(stats.get("breakthrough") or 0.0)
    return {
        "soft_attack": round((sa / w) * width_efficiency, 3),
        "defense": round((dfn / w) * width_efficiency, 3),
        "breakthrough": round((brk / w) * width_efficiency, 3),
    }


def _ic_efficiency(role, stats, width_efficiency):
    """Compute role-weighted combat output per 100 IC."""
    if not stats:
        return 0.0
    ic = max(1.0, float(stats.get("ic_cost") or 0.0))
    sa = float(stats.get("soft_attack") or 0.0)
    ha = float(stats.get("hard_attack") or 0.0)
    dfn = float(stats.get("defense") or 0.0)
    brk = float(stats.get("breakthrough") or 0.0)
    sup = float(stats.get("suppression") or 0.0)
    if role == "armor_spearhead":
        power = (brk * 1.3 + sa * 1.0 + ha * 1.1 + dfn * 0.4) * max(0.3, width_efficiency)
    elif role == "infantry_push":
        power = (sa * 1.4 + brk * 1.1 + dfn * 0.5 + ha * 0.6) * max(0.3, width_efficiency)
    elif role == "garrison":
        power = sup * 25.0 + dfn * 0.3
    else:
        power = (dfn * 0.9 + sa * 1.2 + brk * 0.3 + ha * 0.4) * max(0.3, width_efficiency)
    return round(power * 100.0 / ic, 2)


def _check_constraints(stats, constraints):
    """Evaluate hard user constraints and return (met, violations, penalty)."""
    if not stats:
        return False, ["missing_combat_stats"], 1000.0
    w = float(stats.get("combat_width") or 0.0)
    org = float(stats.get("max_organization") or 0.0)
    ic = float(stats.get("ic_cost") or 0.0)
    prc = float(stats.get("ap_attack") or 0.0)
    violations = []
    penalty = 0.0
    min_w = constraints.get("min_width")
    max_w = constraints.get("max_width")
    min_org = constraints.get("min_org")
    max_ic = constraints.get("max_ic")
    min_prc = constraints.get("min_piercing")
    if min_w is not None and w < min_w - 1e-6:
        violations.append(f"width {w:.1f} < min_width {min_w:.1f}")
        penalty += (min_w - w) * 18.0
    if max_w is not None and w > max_w + 1e-6:
        violations.append(f"width {w:.1f} > max_width {max_w:.1f}")
        penalty += (w - max_w) * 18.0
    if min_org is not None and org < min_org - 1e-6:
        violations.append(f"org {org:.1f} < min_org {min_org:.1f}")
        penalty += (min_org - org) * 12.0
    if max_ic is not None and ic > max_ic + 1e-6:
        violations.append(f"ic {ic:.1f} > max_ic {max_ic:.1f}")
        penalty += (ic - max_ic) * 0.6
    if min_prc is not None and prc < min_prc - 1e-6:
        violations.append(f"piercing {prc:.1f} < min_piercing {min_prc:.1f}")
        penalty += (min_prc - prc) * 14.0
    return len(violations) == 0, violations, round(penalty, 2)


def _optimizer_score(role, stats, reg_counts, sup_keys, width_metrics, constraints):
    """Score a candidate composition under role goals, width efficiency, and constraints."""
    base = _role_score(role, stats, reg_counts, sup_keys)
    eff = width_metrics["width_efficiency"]
    epw = _effective_per_width_stats(stats, eff)
    ic_eff = _ic_efficiency(role, stats, eff)
    met, violations, pen = _check_constraints(stats, constraints)
    score = (
        base
        + eff * 160.0
        + epw["soft_attack"] * 8.0
        + (epw["defense"] * 3.0 if role == "infantry_hold" else epw["breakthrough"] * 4.0)
        + ic_eff * 1.5
        - pen
    )
    if met:
        score += 200.0
    return round(score, 2), met, violations, epw, ic_eff


def _count_template_divisions(state, tmpl):
    """Count deployed divisions currently using `tmpl` from live state."""
    div_cnt = tmpl.get("division_count")
    explicit = int(div_cnt) if isinstance(div_cnt, int) and div_cnt >= 0 else 0
    tid = tmpl.get("id")
    tidx = tmpl.get("index")
    mil = (state or {}).get("military") or {}
    matched = 0
    for u in (mil.get("units") or []):
        if not isinstance(u, dict):
            continue
        eq = ((u.get("logistics") or {}).get("equipment") or {})
        u_tid = eq.get("template_id") or u.get("template_id")
        u_tidx = u.get("template_index")
        if tid and u_tid == tid:
            matched += 1
        elif tidx is not None and u_tidx is not None and u_tidx == tidx:
            matched += 1
    return max(explicit, matched)


def _blend_armor(vals):
    if not vals:
        return 0.0
    return 0.3 * max(vals) + 0.7 * (sum(vals) / len(vals))


def _blend_piercing(vals):
    if not vals:
        return 0.0
    return 0.4 * max(vals) + 0.6 * (sum(vals) / len(vals))


def _init_sim_state(tmpl, cat_by_id, cat_by_key):
    """Create mutable grid + calibrated stats snapshot for beam search."""
    comp = tmpl.get("composition") if isinstance(tmpl.get("composition"), dict) else {}
    reg_grid = comp.get("regiments") or {}
    sup_grid = comp.get("support") or {}
    reg_w = int(reg_grid.get("width") or 5)
    reg_h = int(reg_grid.get("height") or 5)
    sup_h = int(sup_grid.get("height") or 5)

    reg_cells = {}
    reg_cell_keys = {}
    for c in (reg_grid.get("cells") or []):
        if not isinstance(c, dict):
            continue
        cx = int(c.get("x") if c.get("x") is not None else 0)
        cy = int(c.get("y") if c.get("y") is not None else 0)
        pos = (cx, cy)
        if pos in reg_cells:
            # Handle synthetic fixtures that repeat the same coordinates.
            placed = None
            for tx in range(reg_w):
                for ty in range(reg_h):
                    if (tx, ty) not in reg_cells:
                        placed = (tx, ty)
                        break
                if placed is not None:
                    break
            if placed is None:
                continue
            pos = placed
        ckey = c.get("key")
        sid = int(c.get("definition_id") or 0)
        if not sid and ckey and ckey in cat_by_key:
            sid = int(cat_by_key[ckey].get("id") or 0)
        reg_cells[pos] = sid
        reg_cell_keys[pos] = ckey or (cat_by_id.get(sid) or {}).get("key") or f"id_{sid}"

    sup_cells = {}
    sup_cell_keys = {}
    for c in (sup_grid.get("cells") or []):
        if not isinstance(c, dict):
            continue
        cy = int(c.get("y") if c.get("y") is not None else 0)
        pos = (0, cy)
        if pos in sup_cells:
            free_y = next((ty for ty in range(sup_h) if (0, ty) not in sup_cells), None)
            if free_y is None:
                continue
            pos = (0, free_y)
        ckey = c.get("key")
        sid = int(c.get("definition_id") or 0)
        if not sid and ckey and ckey in cat_by_key:
            sid = int(cat_by_key[ckey].get("id") or 0)
        sup_cells[pos] = sid
        sup_cell_keys[pos] = ckey or (cat_by_id.get(sid) or {}).get("key") or f"id_{sid}"

    base_stats = dict(_decode_stats(tmpl.get("combat_stats")) or {})
    if not base_stats:
        base_stats = {k: 0.0 for k in _ADDITIVE_STAT_KEYS}
        base_stats["max_organization"] = 40.0
        base_stats["armor_value"] = 0.0
        base_stats["ap_attack"] = 0.0
        for sid in list(reg_cells.values()) + list(sup_cells.values()):
            rs = _decode_stats((cat_by_id.get(sid) or {}).get("runtime_stats")) or {}
            for k in _ADDITIVE_STAT_KEYS:
                base_stats[k] = base_stats.get(k, 0.0) + float(rs.get(k) or 0.0)

    base_org = float(base_stats.get("max_organization") or 0.0)
    base_arm = float(base_stats.get("armor_value") or 0.0)
    base_prc = float(base_stats.get("ap_attack") or 0.0)

    unit_orgs = []
    unit_arms = []
    unit_prcs = []
    for sid in list(reg_cells.values()) + list(sup_cells.values()):
        rs = _decode_stats((cat_by_id.get(sid) or {}).get("runtime_stats")) or {}
        unit_orgs.append(float(rs["max_organization"]) if "max_organization" in rs else base_org)
        unit_arms.append(float(rs["armor_value"]) if "armor_value" in rs else base_arm)
        unit_prcs.append(float(rs["ap_attack"]) if "ap_attack" in rs else base_prc)

    org_offset = base_org - (sum(unit_orgs) / len(unit_orgs) if unit_orgs else base_org)
    arm_offset = base_arm - _blend_armor(unit_arms) if unit_arms else 0.0
    prc_offset = base_prc - _blend_piercing(unit_prcs) if unit_prcs else 0.0

    return {
        "reg_w": reg_w,
        "reg_h": reg_h,
        "sup_h": sup_h,
        "reg_cells": reg_cells,
        "reg_cell_keys": reg_cell_keys,
        "sup_cells": sup_cells,
        "sup_cell_keys": sup_cell_keys,
        "stats": base_stats,
        "unit_orgs": unit_orgs,
        "unit_arms": unit_arms,
        "unit_prcs": unit_prcs,
        "org_offset": org_offset,
        "arm_offset": arm_offset,
        "prc_offset": prc_offset,
        "steps": [],
        "xp_used": 0.0,
    }


def _apply_sim_move(sim, grid_kind, x, y, sub_item, action, xp_cost, tmpl_idx, cat_by_id):
    """Return a new simulation state after adding or removing one sub-unit."""
    ns = {
        "reg_w": sim["reg_w"],
        "reg_h": sim["reg_h"],
        "sup_h": sim["sup_h"],
        "reg_cells": dict(sim["reg_cells"]),
        "reg_cell_keys": dict(sim["reg_cell_keys"]),
        "sup_cells": dict(sim["sup_cells"]),
        "sup_cell_keys": dict(sim["sup_cell_keys"]),
        "stats": dict(sim["stats"]),
        "unit_orgs": list(sim["unit_orgs"]),
        "unit_arms": list(sim["unit_arms"]),
        "unit_prcs": list(sim["unit_prcs"]),
        "org_offset": sim["org_offset"],
        "arm_offset": sim["arm_offset"],
        "prc_offset": sim["prc_offset"],
        "steps": list(sim["steps"]),
        "xp_used": round(sim["xp_used"] + xp_cost, 2),
    }
    rs = _decode_stats(sub_item.get("runtime_stats")) or {}
    sign = 1.0 if action == "add" else -1.0

    for k in _ADDITIVE_STAT_KEYS:
        delta = float(rs.get(k) or 0.0)
        if k == "manpower":
            delta = float(sub_item.get("manpower") or rs.get("manpower") or 0.0)
        if delta:
            cur = float(ns["stats"].get(k) or 0.0)
            ns["stats"][k] = round(max(0.0, cur + sign * delta), 2 if k != "manpower" else 0)
    if "manpower" in ns["stats"]:
        ns["stats"]["manpower"] = int(round(ns["stats"]["manpower"]))

    base_org = float(sim["stats"].get("max_organization") or 0.0)
    u_org = float(rs["max_organization"]) if "max_organization" in rs else base_org
    u_arm = float(rs["armor_value"]) if "armor_value" in rs else 0.0
    u_prc = float(rs["ap_attack"]) if "ap_attack" in rs else 0.0

    if action == "add":
        if grid_kind == 1:
            ns["sup_cells"][(0, y)] = sub_item["id"]
            ns["sup_cell_keys"][(0, y)] = sub_item.get("key") or f"id_{sub_item['id']}"
        else:
            ns["reg_cells"][(x, y)] = sub_item["id"]
            ns["reg_cell_keys"][(x, y)] = sub_item.get("key") or f"id_{sub_item['id']}"
        ns["unit_orgs"].append(u_org)
        ns["unit_arms"].append(u_arm)
        ns["unit_prcs"].append(u_prc)
    else:
        if grid_kind == 1:
            ns["sup_cells"].pop((0, y), None)
            ns["sup_cell_keys"].pop((0, y), None)
        else:
            ns["reg_cells"].pop((x, y), None)
            ns["reg_cell_keys"].pop((x, y), None)
        for lst, target in ((ns["unit_orgs"], u_org), (ns["unit_arms"], u_arm), (ns["unit_prcs"], u_prc)):
            if lst:
                idx = min(range(len(lst)), key=lambda i: abs(lst[i] - target))
                lst.pop(idx)

    if ns["unit_orgs"]:
        ns["stats"]["max_organization"] = round(
            max(1.0, sum(ns["unit_orgs"]) / len(ns["unit_orgs"]) + ns["org_offset"]), 2
        )
    if ns["unit_arms"]:
        ns["stats"]["armor_value"] = round(
            max(0.0, _blend_armor(ns["unit_arms"]) + ns["arm_offset"]), 2
        )
    if ns["unit_prcs"]:
        ns["stats"]["ap_attack"] = round(
            max(0.0, _blend_piercing(ns["unit_prcs"]) + ns["prc_offset"]), 2
        )

    sec_id = int(sub_item["id"]) if action == "add" else 0
    ns["steps"].append({
        "operation": "military.template_update",
        "parameter": _pack_template_param(tmpl_idx, grid_kind, x, y),
        "secondary": sec_id,
        "grid": "support" if grid_kind == 1 else "regiments",
        "cell": [x, y],
        "action": action,
        "sub_unit_key": sub_item.get("key"),
        "est_xp_cost": xp_cost,
    })
    return ns


def _sim_composition_maps(sim):
    reg_counts = {}
    for k in sim["reg_cell_keys"].values():
        reg_counts[k] = reg_counts.get(k, 0) + 1
    sup_keys = [k for (_, _y), k in sorted(sim["sup_cell_keys"].items())]
    return reg_counts, sup_keys


def _candidate_moves(sim, role, usable, cat_by_id, xp_budget, constraints):
    """Generate legal next single-step template edits within XP budget."""
    moves = []
    xp_left = xp_budget - sim["xp_used"]
    if xp_left < 5.0 - 1e-9:
        return moves

    existing_sup_ids = set(sim["sup_cells"].values())
    used_sup_y = {y for (_, y) in sim["sup_cells"]}
    free_sup_ys = [y for y in range(sim["sup_h"]) if y not in used_sup_y]
    if free_sup_ys and xp_left >= 10.0 - 1e-9:
        next_y = free_sup_ys[0]
        sup_items = [s for s in usable if s.get("is_support") and s.get("id") not in existing_sup_ids]
        # Prioritize role-aligned and piercing support when min_piercing is requested.
        pref_order = {
            "infantry_hold": ("engineer", "artillery", "anti_air", "anti_tank", "recon", "logistics_company"),
            "infantry_push": ("engineer", "artillery", "anti_air", "logistics_company", "recon", "signal_company", "anti_tank"),
            "armor_spearhead": ("engineer", "logistics_company", "mot_recon", "armored_car_recon", "light_tank_recon", "recon", "maintenance_company", "artillery", "anti_air"),
            "garrison": ("military_police", "engineer"),
        }.get(role, ())
        def _sup_rank(item):
            k = item.get("key") or ""
            idx = pref_order.index(k) if k in pref_order else 99
            prc_bonus = -10 if (constraints.get("min_piercing") and k in ("anti_air", "anti_tank")) else 0
            return (prc_bonus, idx, k)
        for s in sorted(sup_items, key=_sup_rank)[:6]:
            moves.append((1, 0, next_y, s, "add", 10.0))

    # Map existing regiment column categories/keys and free slots.
    reg_w, reg_h = sim["reg_w"], sim["reg_h"]
    col_ys = {cx: set() for cx in range(reg_w)}
    col_cats = {}
    col_keys = {}
    existing_cats = set()
    existing_keys = set()
    for (cx, cy), sid in sim["reg_cells"].items():
        if cx in col_ys:
            col_ys[cx].add(cy)
            ckey = sim["reg_cell_keys"].get((cx, cy))
            if ckey:
                col_keys.setdefault(cx, ckey)
                existing_keys.add(ckey)
            cat = (cat_by_id.get(sid) or {}).get("category")
            if cat is not None:
                col_cats.setdefault(cx, cat)
                existing_cats.add(cat)

    cur_w = float(sim["stats"].get("combat_width") or 0.0)
    max_w = constraints.get("max_width")
    cur_ic = float(sim["stats"].get("ic_cost") or 0.0)
    max_ic = constraints.get("max_ic")

    # Add regiment moves.
    reg_items = [s for s in usable if not s.get("is_support")]
    for s in reg_items:
        rstats = _decode_stats(s.get("runtime_stats")) or {}
        add_w = float(rstats.get("combat_width") or 0.0)
        add_ic = float(rstats.get("ic_cost") or 0.0)
        if max_w is not None and cur_w + add_w > max_w + 4.0 and cur_w <= max_w:
            continue
        if max_ic is not None and cur_ic + add_ic > max_ic + 50.0 and cur_ic <= max_ic:
            continue
        bcat = s.get("category")
        bkey = s.get("key")
        placed = None
        cost = 5.0
        for cx in range(reg_w):
            same_cat = bcat is not None and col_cats.get(cx) == bcat
            same_key = bcat is None and bkey and col_keys.get(cx) == bkey
            if (same_cat or same_key) and len(col_ys[cx]) < reg_h:
                cy = next(y for y in range(reg_h) if y not in col_ys[cx])
                placed = (cx, cy)
                break
        if placed is None:
            for cx in range(reg_w):
                if not col_ys[cx]:
                    placed = (cx, 0)
                    known_same = (bcat is not None and bcat in existing_cats) or (bcat is None and bkey in existing_keys)
                    cost = 5.0 if known_same else 25.0
                    break
        if placed is not None and xp_left >= cost - 1e-9:
            moves.append((0, placed[0], placed[1], s, "add", cost))

    # Removal moves (if removing helps trim width/IC/org or replace mismatched sub-units).
    if xp_left >= 5.0 - 1e-9:
        if len(sim["reg_cells"]) > 1:
            seen_reg_id = set()
            for (cx, cy), sid in sorted(sim["reg_cells"].items(), reverse=True):
                if sid in seen_reg_id:
                    continue
                seen_reg_id.add(sid)
                s_obj = cat_by_id.get(sid)
                if s_obj:
                    moves.append((0, cx, cy, s_obj, "remove", 5.0))
        for (_, cy), sid in sorted(sim["sup_cells"].items(), reverse=True):
            s_obj = cat_by_id.get(sid)
            if s_obj:
                moves.append((1, 0, cy, s_obj, "remove", 5.0))

    return moves


def _estimate_retrofit(before_stats, after_stats, steps, cat_by_id, matched_divs):
    """Estimate extra IC, manpower, and equipment to upgrade existing divisions."""
    b_ic = float((before_stats or {}).get("ic_cost") or 0.0)
    a_ic = float((after_stats or {}).get("ic_cost") or 0.0)
    b_mp = int((before_stats or {}).get("manpower") or 0)
    a_mp = int((after_stats or {}).get("manpower") or 0)
    per_div_ic = round(a_ic - b_ic, 2)
    extra_ic_div = round(max(0.0, a_ic - b_ic), 2)
    per_div_mp = a_mp - b_mp

    eq_deltas = {}
    id_by_key = {s.get("key"): s for s in cat_by_id.values() if isinstance(s, dict) and s.get("key")}
    for st in steps:
        key = st.get("sub_unit_key")
        if not key:
            continue
        delta_cnt = 1 if st.get("action") == "add" else -1
        s_obj = id_by_key.get(key) or {}
        for eq in (s_obj.get("equipment") or []):
            if isinstance(eq, dict) and eq.get("equipment"):
                eq_name = eq["equipment"]
                need = _as_float(eq.get("need"))
                if need is None:
                    amt_raw = _as_float(eq.get("amount_raw"))
                    need = (amt_raw / 100000.0) if amt_raw is not None else 0.0
                eq_deltas[eq_name] = round(eq_deltas.get(eq_name, 0.0) + delta_cnt * need, 2)

    eq_rows = []
    for eq_name, per_div_amt in sorted(eq_deltas.items()):
        if abs(per_div_amt) > 1e-6:
            eq_rows.append({
                "equipment": eq_name,
                "per_division_delta": per_div_amt,
                "fleet_total_delta": round(per_div_amt * matched_divs, 2),
            })

    return {
        "matched_divisions": matched_divs,
        "per_division_ic_delta": per_div_ic,
        "per_division_extra_ic": extra_ic_div,
        "total_extra_ic": round(extra_ic_div * matched_divs, 2),
        "per_division_manpower_delta": per_div_mp,
        "total_extra_manpower": per_div_mp * matched_divs,
        "equipment_deltas": eq_rows,
    }


def optimize_template(state, *, params=None, game_root=None):
    """Interactive constraint solver for HOI4 division templates using live stats & defines.

    Optional `params`:
      - terrain: 'plains'|'forest'|'hills'|'mountain'|'urban'|'jungle'|'marsh'|'desert'|'mixed'
      - role: 'infantry_hold'|'infantry_push'|'armor_spearhead'|'garrison'
      - min_width / max_width / min_org / max_ic / min_piercing / max_xp / base_template_index
    """
    mil = (state or {}).get("military") or {}
    trn = mil.get("training") if isinstance(mil.get("training"), dict) else {}
    if not trn or trn.get("available") is False:
        return {"available": False, "reason": "TRAINING_DOMAIN_UNAVAILABLE"}

    p = dict(params) if isinstance(params, dict) else {}
    warnings = []

    raw_role = str(p.get("role") or "infantry_hold").strip().lower()
    if raw_role not in ROLES:
        warnings.append(f"unknown role '{raw_role}', fell back to 'infantry_hold'")
        role = "infantry_hold"
    else:
        role = raw_role

    defines_bundle = hoi4_defines.get_hoi4_defines(game_root)
    terrain_weights, terrain_mode, t_warn = _resolve_terrain_weights(p.get("terrain"), defines_bundle)
    if t_warn:
        warnings.append(t_warn)

    constraints = {
        "min_width": _as_float(p.get("min_width")),
        "max_width": _as_float(p.get("max_width")),
        "min_org": _as_float(p.get("min_org")),
        "max_ic": _as_float(p.get("max_ic")),
        "min_piercing": _as_float(p.get("min_piercing")),
    }

    xp_scale = float(trn.get("army_xp_scale") or 100000.0)
    live_army_xp = round(float(trn.get("army_xp_raw") or 0) / xp_scale, 2)
    max_xp_param = _as_float(p.get("max_xp"))
    xp_budget = max(0.0, max_xp_param) if max_xp_param is not None else live_army_xp
    top_k = max(1, min(5, int(p.get("top_k") or 3)))

    catalog = [s for s in (trn.get("sub_unit_catalog") or []) if isinstance(s, dict)]
    cat_by_id = {s.get("id"): s for s in catalog if s.get("id") is not None}
    cat_by_key = {s.get("key"): s for s in catalog if s.get("key")}
    usable = [
        s for s in catalog
        if s.get("unlocked") is True and s.get("can_design") is True and s.get("can_train", True)
    ]
    raw_templates = [t for t in (trn.get("templates") or []) if isinstance(t, dict)]
    if not raw_templates:
        return {"available": False, "reason": "NO_TEMPLATES_AVAILABLE"}

    rankings = []
    tmpl_by_idx = {}
    for t in raw_templates:
        idx = t.get("index")
        tmpl_by_idx[idx] = t
        stats = _decode_stats(t.get("combat_stats"))
        comp = t.get("composition") if isinstance(t.get("composition"), dict) else {}
        reg_counts = {}
        sup_keys = []
        if comp.get("available") is True:
            for c in ((comp.get("regiments") or {}).get("cells") or []):
                if isinstance(c, dict) and c.get("key"):
                    reg_counts[c["key"]] = reg_counts.get(c["key"], 0) + 1
            sup_keys = [
                c["key"] for c in ((comp.get("support") or {}).get("cells") or [])
                if isinstance(c, dict) and c.get("key")
            ]
        w_metrics = _compute_width_metrics((stats or {}).get("combat_width"), terrain_weights, defines_bundle)
        score, met, violations, epw, ic_eff = _optimizer_score(
            role, stats, reg_counts, sup_keys, w_metrics, constraints
        )
        rankings.append({
            "index": idx,
            "id": t.get("id"),
            "name": t.get("name"),
            "division_count": _count_template_divisions(state, t),
            "regiments": reg_counts,
            "support": sup_keys,
            "constraints_met": met,
            "violations": violations,
            "combat_stats": stats,
            "width_efficiency": w_metrics["width_efficiency"],
            "avg_over_width_penalty": w_metrics["avg_over_width_penalty"],
            "effective_per_width": epw,
            "ic_efficiency": ic_eff,
            "score": score,
        })
    rankings.sort(key=lambda r: (1 if r["constraints_met"] else 0, r["score"]), reverse=True)

    req_base = p.get("base_template_index")
    if req_base is not None:
        try:
            req_idx = int(req_base)
        except (TypeError, ValueError):
            return {"available": False, "reason": "INVALID_BASE_TEMPLATE_INDEX"}
        base_tmpl = tmpl_by_idx.get(req_idx)
        if base_tmpl is None:
            return {
                "available": False,
                "reason": "BASE_TEMPLATE_NOT_FOUND",
                "available_indices": [t.get("index") for t in raw_templates],
            }
    else:
        best_rank = max(
            rankings,
            key=lambda r: (_role_score(role, r["combat_stats"], r["regiments"], r["support"]), 1 if r["constraints_met"] else 0, r["score"]),
        )
        base_tmpl = tmpl_by_idx[best_rank["index"]]

    base_idx = base_tmpl.get("index")
    base_rank = next(r for r in rankings if r["index"] == base_idx)
    comp = base_tmpl.get("composition") if isinstance(base_tmpl.get("composition"), dict) else {}

    upgrade_candidates = []
    if comp.get("available") is True and usable:
        init_sim = _init_sim_state(base_tmpl, cat_by_id, cat_by_key)
        beam_width = 10
        max_depth = 6
        beam = [init_sim]
        best_by_sig = {}

        def _sig(sim_obj):
            rc, sk = _sim_composition_maps(sim_obj)
            return (tuple(sorted(rc.items())), tuple(sorted(sk)))

        base_sig = _sig(init_sim)
        for _depth in range(max_depth):
            next_pool = []
            for cur in beam:
                for gk, cx, cy, sub_item, action, cost in _candidate_moves(
                    cur, role, usable, cat_by_id, xp_budget, constraints
                ):
                    nxt = _apply_sim_move(cur, gk, cx, cy, sub_item, action, cost, base_idx, cat_by_id)
                    sig = _sig(nxt)
                    if sig == base_sig:
                        continue
                    rc, sk = _sim_composition_maps(nxt)
                    wm = _compute_width_metrics(nxt["stats"].get("combat_width"), terrain_weights, defines_bundle)
                    sc, met, viol, epw, ic_eff = _optimizer_score(
                        role, nxt["stats"], rc, sk, wm, constraints
                    )
                    # Mild tie-breaker preferring fewer XP spent for equal quality.
                    rank_key = (1 if met else 0, sc - nxt["xp_used"] * 0.15)
                    prev = best_by_sig.get(sig)
                    if prev is None or rank_key > prev[0]:
                        best_by_sig[sig] = (rank_key, nxt, wm, sc, met, viol, epw, ic_eff, rc, sk)
                    next_pool.append((rank_key, nxt))
            if not next_pool:
                break
            next_pool.sort(key=lambda item: item[0], reverse=True)
            seen_beam = set()
            beam = []
            for _rk, cand in next_pool:
                s = _sig(cand)
                if s not in seen_beam:
                    seen_beam.add(s)
                    beam.append(cand)
                    if len(beam) >= beam_width:
                        break

        sorted_cands = sorted(best_by_sig.values(), key=lambda item: item[0], reverse=True)
        matched_divs = base_rank["division_count"]
        before_stats = dict(base_rank["combat_stats"] or {})
        # Inspect live equipment deficits and active MIL production so paper-optimal upgrades warn when un-manufacturable!
        inv_sh = ((state.get("inventory") or {}).get("shortages") or {})
        sh_scale = float(inv_sh.get("fixed_scale") or 100000.0)
        live_deficits = {}
        for se in (inv_sh.get("entries") or []):
            if not isinstance(se, dict) or not se.get("equipment"):
                continue
            bal = se.get("balance_raw")
            if bal is not None and float(bal) < 0:
                live_deficits[str(se["equipment"]).lower()] = abs(float(bal)) / sh_scale
            elif float(se.get("deficit") or 0) > 0:
                live_deficits[str(se["equipment"]).lower()] = float(se["deficit"])
        prod_mils_by_eq = {}
        for ln in ((state.get("production") or {}).get("lines") or []):
            if isinstance(ln, dict) and ln.get("equipment"):
                eq_k = str(ln["equipment"]).lower()
                prod_mils_by_eq[eq_k] = prod_mils_by_eq.get(eq_k, 0) + int(ln.get("requested_factories") or ln.get("active_factories") or 0)

        def _stockpile_feasibility(retrofit_est):
            blocked = []
            for row in (retrofit_est.get("equipment_deltas") or []):
                flt_d = float(row.get("fleet_total_delta") or 0.0)
                if flt_d <= 0:
                    continue
                eq_n = str(row.get("equipment") or "").lower()
                # Check matching production line (e.g. artillery_equipment matches artillery_equipment_1)
                mils_on = sum(m for k, m in prod_mils_by_eq.items() if eq_n in k or k.startswith(eq_n.replace("_equipment", "")))
                cur_def = sum(d for k, d in live_deficits.items() if eq_n in k or k in eq_n)
                if mils_on <= 0 and flt_d >= 20:
                    blocked.append({"equipment": eq_n, "needed": round(flt_d, 1), "active_mils": 0, "current_deficit": round(cur_def, 1), "issue": "NO_MIL_PRODUCTION"})
                elif cur_def >= 2000 and flt_d >= 200:
                    blocked.append({"equipment": eq_n, "needed": round(flt_d, 1), "active_mils": mils_on, "current_deficit": round(cur_def, 1), "issue": "SEVERE_EXISTING_DEFICIT"})
            return {"feasible_now": len(blocked) == 0, "blocked_equipment": blocked}

        for rank_num, (_rk, nxt, wm, sc, met, viol, epw, ic_eff, rc, sk) in enumerate(sorted_cands[:top_k], start=1):
            after_stats = {
                k: v for k, v in nxt["stats"].items()
                if k in ("combat_width", "max_organization", "soft_attack", "hard_attack", "defense", "breakthrough", "armor_value", "ap_attack", "ic_cost", "manpower", "entrenchment", "recon", "suppression", "supply_consumption")
            }
            stats_delta = {}
            for k in ("combat_width", "max_organization", "soft_attack", "hard_attack", "defense", "breakthrough", "armor_value", "ap_attack", "ic_cost", "manpower"):
                bv = float(before_stats.get(k) or 0.0)
                av = float(after_stats.get(k) or 0.0)
                if abs(av - bv) > 1e-6:
                    stats_delta[k] = int(round(av - bv)) if k == "manpower" else round(av - bv, 2)
            retrofit_est = _estimate_retrofit(before_stats, after_stats, nxt["steps"], cat_by_id, matched_divs)
            st_feas = _stockpile_feasibility(retrofit_est)
            upgrade_candidates.append({
                "rank": rank_num,
                "base_template_index": base_idx,
                "base_template_name": base_tmpl.get("name"),
                "constraints_met": met,
                "violations": viol,
                "xp_cost": nxt["xp_used"],
                "xp_budget": xp_budget,
                "affordable": nxt["xp_used"] <= live_army_xp + 1e-9,
                "stockpile_feasibility": st_feas,
                "score": sc,
                "width_efficiency": wm["width_efficiency"],
                "avg_over_width_penalty": wm["avg_over_width_penalty"],
                "width_packing": wm["by_directions"],
                "effective_per_width": epw,
                "ic_efficiency": ic_eff,
                "before_stats": before_stats,
                "after_stats": after_stats,
                "stats_delta": stats_delta,
                "final_composition": {"regiments": rc, "support": sk},
                "army_retrofit_estimate": retrofit_est,
                "steps": nxt["steps"],
            })
        if upgrade_candidates and not upgrade_candidates[0]["stockpile_feasibility"]["feasible_now"]:
            warnings.append(
                "STOCKPILE_OR_PRODUCTION_DEFICIT_DEFER_UPGRADE: top paper upgrade adds equipment with 0 MIL production or severe deficit; "
                "duplicate template (military.template_duplicate) for elite assault units or clear core rifle deficits before fleet-wide retrofit."
            )
    elif comp.get("available") is not True:
        warnings.append("BASE_TEMPLATE_COMPOSITION_UNAVAILABLE")

    return {
        "available": True,
        "defines_source": defines_bundle.get("source"),
        "role": role,
        "terrain": terrain_mode,
        "constraints": {k: v for k, v in constraints.items() if v is not None},
        "army_xp": live_army_xp,
        "xp_budget": xp_budget,
        "template_edit_available": bool(trn.get("template_edit_available")),
        "base_template": base_rank,
        "template_rankings": rankings,
        "upgrade_candidates": upgrade_candidates,
        **({"warnings": warnings} if warnings else {}),
    }

