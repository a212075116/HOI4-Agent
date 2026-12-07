import argparse
import copy
import ctypes
import json
import os
from pathlib import Path
import struct
import re
import time
from observe import observe
from order_options import validate_order_quote
from campaign_slots import valid_slot
from private_host_scope import private_host_allowed
from production_observation import integrate_production_capability,validate_production_create

ROOT = next((p for p in Path(__file__).resolve().parents if (p / "bridge_project.json").is_file() and (p / "tools" / "act.py").is_file()), None)
if ROOT is None:
    raise RuntimeError("PROJECT_ROOT_NOT_FOUND")
REQUEST = struct.Struct("<IIIIQQQQQII")
UNIT_REQUEST = struct.Struct("<IIIIQQQQQIIQ")
RESPONSE = struct.Struct("<IIIIQQQIIiiQ")
CODES = ("OK", "BAD_REQUEST", "DUPLICATE", "SESSION_MISMATCH", "WORLD_MISMATCH", "REVISION_MISMATCH", "EXPIRED", "CONTEXT_UNAVAILABLE", "BUSY", "NATIVE_FAILED", "TIMEOUT", "OVERSHOOT", "SAVE_EXISTS", "SAVE_NOT_FOUND", "EVENT_REQUIRED", "ATTENTION_REQUIRED", "PEACE_REQUIRED")

def ticks():
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetTickCount64.restype = ctypes.c_ulonglong
    return kernel.GetTickCount64()

def exchange(host, pid, payload, timeout=125):
    host = Path(host).resolve()
    if not private_host_allowed(host, ROOT):
        raise ValueError("PRIVATE_HOST_REQUIRED")
    fields = (UNIT_REQUEST if len(payload)==UNIT_REQUEST.size else REQUEST).unpack(payload)
    request_id = fields[4]
    folder = host / "reports"
    request = folder / ("actions-" + str(pid) + ".request")
    response = folder / ("action-" + str(pid) + "-" + format(request_id, "016x") + ".response")
    if response.exists():
        raise ValueError("RECEIPT_ALREADY_EXISTS")
    temp = folder / ("action-" + str(pid) + "-" + format(request_id, "016x") + ".tmp")
    try:
        with temp.open("xb") as file:
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        os.link(temp, request)
    finally:
        temp.unlink(missing_ok=True)
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        if response.exists():
            try:
                data = response.read_bytes()
            except (PermissionError, FileNotFoundError):
                time.sleep(0.001)
                continue
            if len(data) != RESPONSE.size:
                raise ValueError("INVALID_RECEIPT_SIZE")
            magic, version, size, status, identity, world, revision, code, paused, before, after, done = RESPONSE.unpack(data)
            if magic != 0x31414348 or version != 1 or size != 64 or identity != request_id or code >= len(CODES) or status not in (2,3,4) or paused>2:
                raise ValueError("INVALID_RECEIPT")
            return dict(request_id=str(identity), status={2:"completed",3:"rejected",4:"cancelled"}.get(status,"unknown"), code=CODES[code], world=world, action_revision=revision, paused=None if paused>1 else bool(paused), before_raw=before, after_raw=after, done_ms=done, receipt_path=str(response))
        time.sleep(0.001)
    raise TimeoutError("RECEIPT_TIMEOUT_DO_NOT_BLINDLY_RETRY id=" + str(request_id) + " path=" + str(response))

def bounded_interruption_hour(receipt,start,observed,hours):
    return (type(hours)is int and type(start)is int and type(observed)is int and hours>0 and receipt.get('status')=='completed' and receipt.get('code')in ('EVENT_REQUIRED','ATTENTION_REQUIRED','PEACE_REQUIRED') and
            receipt.get('before_raw')==start and type(receipt.get('after_raw'))is int and start<=receipt['after_raw']<observed==receipt['after_raw']+1<=start+hours)

def interruption_receipt_matches(receipt,start,observed,hours):
    if receipt.get('after_raw')==observed:return True
    proof=receipt.get('post_time_frame',{})
    if not isinstance(proof,dict):return False
    return (bounded_interruption_hour(receipt,start,observed,hours) and proof.get('request_id')==receipt.get('request_id') and
            proof.get('native_after_raw')==receipt.get('after_raw') and proof.get('observed_after_raw')in (receipt['after_raw'],observed) and
            proof.get('published_ms',0)>receipt.get('done_ms',0) and proof.get('scope')in ('first_game_frame_publication_after_native_receipt','bounded_interruption_post_receipt_hour'))

def wait_post_time_frame(pid,before,receipt,timeout=5,*,max_hours=None):
    deadline=time.monotonic()+timeout
    while True:
        try:
            after=observe(pid)
            if after["session"]!=before["session"] or after["world"]!=before["world"]:
                raise ValueError("NATIVE_COMPLETED_WORLD_CHANGED_DO_NOT_RETRY:"+receipt["request_id"])
            observed=after["state"]["date"]["raw"]
            late=bounded_interruption_hour(receipt,before.get('state',{}).get('date',{}).get('raw'),observed,max_hours)
            if after["published_ms"]>receipt["done_ms"] and after.get("time",{}).get("paused") and (observed==receipt["after_raw"] or late):
                return dict(state_revision=after["state_revision"],published_ms=after["published_ms"],request_id=receipt.get('request_id'),native_after_raw=receipt["after_raw"],observed_after_raw=observed,scope="bounded_interruption_post_receipt_hour" if late else "first_game_frame_publication_after_native_receipt")
        except ValueError as error:
            if str(error)!="SNAPSHOT_STALE":raise
        if time.monotonic()>=deadline:raise TimeoutError("NATIVE_COMPLETED_POST_FRAME_TIMEOUT_DO_NOT_RETRY id="+receipt["request_id"]+" receipt="+receipt["receipt_path"])
        time.sleep(.02)

def require_native_method(host,pid,snapshot,method,query="politics.observe",domain="diplomacy"):
    result=act(host,pid,query,snapshot=snapshot)
    if result.get("code")!="OK":raise ValueError("NATIVE_METHOD_CATALOG_UNAVAILABLE")
    current=observe(pid)
    if any(current.get(k)!=snapshot.get(k) for k in ("session","world","action_revision")):
        raise ValueError("NATIVE_METHOD_CONTEXT_CHANGED")
    catalog=result.get(query.split(".")[0],{}).get(domain,{})
    if (catalog.get("capability_catalog_version")!=1 or
            method not in catalog.get("supported_actions",[])):
        raise ValueError("NATIVE_METHOD_UNAVAILABLE")
    return catalog


def encode_wait_config(attention,request,world):
    if attention is None:attention=dict(research_idle=True,focus_idle=True,required_events=True,units=[])
    if not isinstance(attention,dict) or (set(attention)-{"watch_territory_loss"})!={"research_idle","focus_idle","required_events","units"}:raise ValueError("WAIT_CONFIG_FIELDS_REQUIRED")
    if any(type(attention[k])is not bool for k in ("research_idle","focus_idle","required_events")):raise ValueError("WAIT_BOOLEAN_FLAGS_REQUIRED")
    if "watch_territory_loss" in attention and type(attention["watch_territory_loss"]) is not bool:raise ValueError("WAIT_BOOLEAN_FLAGS_REQUIRED")
    units=attention["units"]
    if not isinstance(units,list) or len(units)>128:raise ValueError("WAIT_WATCH_LIST_INVALID")
    flags=sum((1<<i) for i,k in enumerate(("research_idle","focus_idle","required_events","watch_territory_loss")) if attention.get(k));rows=[];seen=set()
    for item in units:
        if not isinstance(item,dict) or set(item)!={"unit","combat","organization_below_raw"}:raise ValueError("WAIT_WATCH_FIELDS_REQUIRED")
        u=item['unit'];org=item['organization_below_raw'];combat=item['combat']
        if not isinstance(u,str) or not re.fullmatch('[0-9a-f]{16}',u) or int(u,16)==0 or u in seen or type(combat)is not bool or (org is not None and (type(org)is not int or not 0<=org<=100000)):raise ValueError("WAIT_WATCH_INVALID")
        seen.add(u);rows.append(struct.pack('<QII',int(u,16),0xffffffff if org is None else org,int(combat)))
    return struct.pack('<IIIIQQ',0x31575448,1,len(rows),flags,request,world)+b''.join(rows)


def validate_wait_watch_capabilities(attention,catalog):
    if not attention or not attention.get("units"):return
    encode_wait_config(attention,1,1)
    legacy=catalog.get("unit_watch_conditions_available")
    for watch in attention["units"]:
        if watch["combat"] and catalog.get("unit_combat_watch_available",legacy) is False:raise ValueError("WAIT_UNIT_COMBAT_WATCH_UNAVAILABLE")
        if watch["organization_below_raw"] is not None and catalog.get("unit_organization_watch_available",legacy) is False:raise ValueError("WAIT_UNIT_ORGANIZATION_WATCH_UNAVAILABLE")


def encode_offensive_selection(units,request,instance,world,revision,army,choice):
    if not isinstance(units,list) or not 1<=len(units)<=4096 or any(not isinstance(x,str)or not re.fullmatch('[0-9a-f]{16}',x)or not int(x,16)for x in units)or len(set(units))!=len(units):raise ValueError("OFFENSIVE_SELECTED_UNITS_INVALID")
    return struct.pack('<IIIIQQQQII',0x31534f48,1,56+len(units)*8,len(units),request,instance,world,revision,army,choice)+struct.pack('<'+'Q'*len(units),*(int(x,16)for x in units))

def validate_wait_receipt(detail,result,hours,attention,catalog):
    if (not isinstance(detail,dict) or detail.get('config_version')!=1 or type(detail.get('reason_mask'))is not int or not 0<=detail['reason_mask']<=127 or
            type(detail.get('hour_checks'))is not int or not 0<=detail['hour_checks']<=hours or type(detail.get('initial_stop'))is not bool or
            not isinstance(detail.get('unit'),str) or not re.fullmatch('[0-9a-f]{16}',detail['unit'])):raise ValueError('INVALID_WAIT_RECEIPT_DO_NOT_RESEND')
    mask=detail['reason_mask']
    if (result['code']=='OK' and (mask or detail['hour_checks']!=hours) or
            result['code']=='ATTENTION_REQUIRED' and not mask or
            detail['initial_stop'] and (detail['hour_checks'] or result['after_raw']!=result['before_raw'])):raise ValueError('INCONSISTENT_WAIT_RECEIPT_DO_NOT_RESEND')
    if mask&32 and (mask&24 or result['code']!='ATTENTION_REQUIRED' or not isinstance(catalog,dict) or catalog.get('unit_unavailable_reason_available') is not True):
        raise ValueError('UNIT_UNAVAILABLE_REASON_NOT_SUPPORTED_DO_NOT_RESEND')
    if mask&64 and (result['code']!='ATTENTION_REQUIRED' or not isinstance(attention,dict) or attention.get('watch_territory_loss') is not True or not isinstance(catalog,dict) or catalog.get('territory_loss_watch_available') is not True):
        raise ValueError('TERRITORY_LOST_REASON_NOT_SUPPORTED_DO_NOT_RESEND')
    watched={x['unit']for x in (attention or {}).get('units',[])}
    if (mask&56 and detail['unit'] not in watched or not mask&56 and detail['unit']!='0000000000000000'):raise ValueError('INVALID_WAIT_UNIT_RECEIPT_DO_NOT_RESEND')
    return detail


def encode_designer_spec(spec):
    """Validate and serialize an ASCII key=value spec for equipment.create_variant."""
    if not isinstance(spec, dict):
        raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
    base_var = spec.get("base_variant")
    type_key = spec.get("type") or spec.get("type_key")
    if base_var is not None:
        if not isinstance(base_var, str) or not re.fullmatch(r"[0-9a-fA-F]{16}", base_var.strip()) or not int(base_var.strip(), 16):
            raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
        base_var = base_var.strip().lower()
    if type_key is not None:
        if not isinstance(type_key, str) or not re.fullmatch(r"[A-Za-z0-9_.\-]{1,96}", type_key.strip()):
            raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
        type_key = type_key.strip()
    if not base_var and not type_key:
        raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
    lines = []
    if base_var:
        lines.append(f"base_variant={base_var}")
    if type_key:
        lines.append(f"type={type_key}")
    name = spec.get("name")
    if name is not None:
        if not isinstance(name, str):
            raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
        clean_name = "".join(ch for ch in name.strip() if 32 <= ord(ch) <= 126 and ch not in ("\r", "\n"))[:63]
        if clean_name:
            lines.append(f"name={clean_name}")
    mio = spec.get("mio") or spec.get("mio_id")
    if mio is not None:
        if not isinstance(mio, str) or not re.fullmatch(r"[0-9a-fA-F]{16}", mio.strip()):
            raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
        lines.append(f"mio={mio.strip().lower()}")
    if "mark_obsolete" in spec:
        lines.append(f"mark_obsolete={1 if spec['mark_obsolete'] else 0}")
    if "replace_lines" in spec:
        lines.append(f"replace_lines={1 if spec['replace_lines'] else 0}")
    modules = spec.get("modules")
    if modules is not None:
        if not isinstance(modules, dict) or len(modules) > 32:
            raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
        for slot_k, mod_k in modules.items():
            if not isinstance(slot_k, str) or not re.fullmatch(r"[A-Za-z0-9_.\-]{1,96}", slot_k.strip()):
                raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
            mk_str = "empty" if mod_k in (None, "", "empty", "none") else str(mod_k).strip()
            if not re.fullmatch(r"[A-Za-z0-9_.\-]{1,96}", mk_str):
                raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
            lines.append(f"module={slot_k.strip()}:{mk_str}")
    upgrades = spec.get("upgrades")
    if upgrades is not None:
        if not isinstance(upgrades, dict) or len(upgrades) > 16:
            raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
        for upg_k, lv in upgrades.items():
            if not isinstance(upg_k, str) or not re.fullmatch(r"[A-Za-z0-9_.\-]{1,96}", upg_k.strip()):
                raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
            if type(lv) is not int or not 0 <= lv <= 30:
                raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
            lines.append(f"upgrade={upg_k.strip()}:{lv}")
    return "\n".join(lines) + "\n"


def encode_intel_operation_spec(spec):
    """Validate and serialize an ASCII key=value spec for intelligence.start_operation."""
    if not isinstance(spec, dict):
        raise ValueError("INTEL_OPERATION_SPEC_INVALID")
    op_key = spec.get("op") or spec.get("operation_key") or spec.get("key")
    if not isinstance(op_key, str) or not re.fullmatch(r"[A-Za-z0-9_.\-]{1,96}", op_key.strip()):
        raise ValueError("INTEL_OPERATION_SPEC_INVALID")
    target = spec.get("target") if "target" in spec else spec.get("target_country_id")
    if type(target) is not int or not 1 <= target <= 32767:
        raise ValueError("INTEL_OPERATION_SPEC_INVALID")
    auto_commence = 1 if spec.get("auto_commence", True) else 0
    auto_repeat = 1 if spec.get("auto_repeat", False) else 0
    lines = [
        f"op={op_key.strip()}",
        f"target={target}",
        f"auto_commence={auto_commence}",
        f"auto_repeat={auto_repeat}",
    ]
    if spec.get("province") is not None:
        prov = spec.get("province")
        if type(prov) is not int or not 1 <= prov <= 100000:
            raise ValueError("INTEL_OPERATION_SPEC_INVALID")
        lines.append(f"province={prov}")
    operatives = spec.get("operatives")
    if operatives is not None:
        if not isinstance(operatives, list) or len(operatives) > 8:
            raise ValueError("INTEL_OPERATION_SPEC_INVALID")
        for op_id in operatives:
            if not isinstance(op_id, str) or not re.fullmatch(r"[0-9a-fA-F]{16}", op_id.strip()) or not int(op_id.strip(), 16):
                raise ValueError("INTEL_OPERATION_SPEC_INVALID")
            lines.append(f"operative={op_id.strip().lower()}")
    return "\n".join(lines) + "\n"


def encode_invasion_spec(spec, *, is_paradrop=False):
    """Validate and serialize an ASCII key=value spec for naval_invasion_create / paradrop_create."""
    if not isinstance(spec, dict):
        raise ValueError("INVASION_OR_PARADROP_SPEC_INVALID")
    targets = spec.get("targets")
    if targets is None and spec.get("target") is not None:
        targets = [spec.get("target")]
    if not isinstance(targets, list) or not targets or len(targets) > (1 if is_paradrop else 16):
        raise ValueError("INVASION_OR_PARADROP_SPEC_INVALID")
    lines = []
    seen_t = set()
    for tp in targets:
        if type(tp) is not int or not 1 <= tp <= 100000 or tp in seen_t:
            raise ValueError("INVASION_OR_PARADROP_SPEC_INVALID")
        seen_t.add(tp)
        lines.append(f"target={tp}")
    if not is_paradrop and "floating_harbor" in spec:
        lines.append(f"floating_harbor={1 if spec['floating_harbor'] else 0}")
    units = spec.get("units")
    if units is not None:
        if not isinstance(units, list) or len(units) > 64:
            raise ValueError("INVASION_OR_PARADROP_SPEC_INVALID")
        for uid in units:
            if not isinstance(uid, str) or not re.fullmatch(r"[0-9a-fA-F]{16}", uid.strip()) or not int(uid.strip(), 16):
                raise ValueError("INVASION_OR_PARADROP_SPEC_INVALID")
            lines.append(f"unit={uid.strip().lower()}")
    return "\n".join(lines) + "\n"


def encode_send_ll_spec(spec):
    """Validate and serialize an ASCII key=value spec for diplomacy.send_lend_lease."""
    if not isinstance(spec, dict):
        raise ValueError("SEND_LEND_LEASE_SPEC_INVALID")
    mode = str(spec.get("mode", "once")).strip().lower()
    if mode not in ("once", "monthly", "monthly_pct", "cancel"):
        raise ValueError("SEND_LEND_LEASE_SPEC_INVALID")
    lines = [f"mode={mode}"]
    if mode == "cancel":
        return "\n".join(lines) + "\n"
    amount = spec.get("amount")
    if type(amount) is not int or not 1 <= amount <= 10000000:
        raise ValueError("SEND_LEND_LEASE_SPEC_INVALID")
    if "variant_index" in spec and spec["variant_index"] is not None:
        vi = spec["variant_index"]
        if type(vi) is not int or not 0 <= vi < 4096:
            raise ValueError("SEND_LEND_LEASE_SPEC_INVALID")
        lines.append(f"variant_index={vi}")
    elif isinstance(spec.get("equipment"), str) and re.fullmatch(r"[A-Za-z0-9_.\-\s]{1,96}", spec["equipment"].strip()):
        lines.append(f"equipment={spec['equipment'].strip()}")
    else:
        raise ValueError("SEND_LEND_LEASE_SPEC_INVALID")
    lines.append(f"amount={amount}")
    return "\n".join(lines) + "\n"


def encode_volunteers_spec(units):
    """Validate and serialize optional explicit unit list for diplomacy.send_volunteers."""
    if not isinstance(units, list) or not 1 <= len(units) <= 64:
        raise ValueError("VOLUNTEERS_SPEC_INVALID")
    lines = []
    seen = set()
    for uid in units:
        if not isinstance(uid, str) or not re.fullmatch(r"[0-9a-fA-F]{16}", uid.strip()):
            raise ValueError("VOLUNTEERS_SPEC_INVALID")
        low = uid.strip().lower()
        if not int(low, 16) or low in seen:
            raise ValueError("VOLUNTEERS_SPEC_INVALID")
        seen.add(low)
        lines.append(f"unit={low}")
    return "\n".join(lines) + "\n"


def act(host, pid, operation, hours=0, snapshot=None, technology=0, unit=None, on_request=None, attention=None, selected_units=None, localization_keys=None, provinces=None, states=None, designer_spec=None, intel_op_spec=None, invasion_spec=None, send_ll_spec=None):
    if operation not in ("events.accept_popup","construction.cancel","construction.queue_province","construction.build_railway","military.unit_disband","military.unit_change_template","military.fallback_create","military.area_defense_create","military.naval_invasion_create","military.paradrop_create","military.activate_ability","military.cancel_training","military.template_duplicate","military.leader_learn_trait","localization.resolve","diplomacy.call_ally","diplomacy.faction_action","diplomacy.send_volunteers","diplomacy.recall_volunteers","diplomacy.send_lend_lease","focus.describe","world.observe","military.leader_recruit","map.observe","research.assign_scientist","research.start_special_project","military.army_create_all","military.army_split_half","military.leader_promote","military.army_group_create","military.army_group_assign","military.army_group_leader_assign","military.template_update","politics.select_idea","politics.replace_idea","politics.change_subject_autonomy","politics.release_nation","officer_corps.unlock_grand_doctrine","officer_corps.unlock_sub_doctrine","production.set_mio","production.swap_variant","production.set_conversion","production.create_naval","production.assign_dockyards","mio.observe","mio.unlock_trait","mio.set_policy","research.close_screen","events.dismiss_popup","peace.select_take_state","peace.select_puppet","peace.select_action","peace.submit","peace.done","peace.pass","supply.set_motorization","military.order_options","time.pause", "time.wait", "time.advance", "research.observe", "research.start", "research.replace", "construction.observe", "construction.queue", "production.observe", "production.assign", "production.create", "focus.observe", "focus.select", "military.observe", "military.redeploy", "inventory.observe", "campaign.save", "campaign.load", "military.move", "military.attack", "military.cancel", "politics.observe", "politics.select_law", "campaign.observe", "events.observe", "events.choose", "politics.appoint_advisor", "trade.import", "trade.modify", "trade.cancel", "military.train", "military.deploy", "military.offensive_delete","military.offensive_options","military.offensive_create","military.offensive_create_selected","military.plan_enable","military.plan_disable","military.frontline_options", "military.frontline_create", "military.frontline_delete", "military.army_leader_options", "military.army_leader_assign", "military.army_training", "military.plan_assign", "military.army_assign", "military.army_create", "military.exercise", "diplomacy.improve_relations", "diplomacy.stop_improving", "diplomacy.request_military_access", "diplomacy.send_attache", "diplomacy.request_market_access", "diplomacy.request_lend_lease", "market.observe", "market.purchase", "market.sell", "equipment.designer_observe", "equipment.create_variant", "occupation.observe", "occupation.set_law", "occupation.set_garrison_template", "intelligence.observe", "intelligence.create_agency", "intelligence.upgrade_agency", "intelligence.recruit_operative", "intelligence.assign_operative_mission", "intelligence.start_operation", "intelligence.set_decryption", "intelligence.activate_decryption", "intelligence.become_spymaster", "air.training", "air.assign_region", "air.mission_enable", "air.mission_disable", "air.region_options", "air.deploy_wing", "air.rebase_wing", "air.disband_wing", "navy.fleet_region_options", "navy.add_fleet_region", "navy.set_mission", "navy.return_home", "navy.set_engagement", "navy.set_repair_mode", "navy.refit_ship", "decisions.describe", "decisions.select", "diplomacy.justification_options", "diplomacy.justify_state","diplomacy.cancel_justification","diplomacy.declaration_options","diplomacy.declare_war") or (operation in ("time.advance","time.wait") and (type(hours)is not int or not 1 <= hours <= (720 if operation=="time.wait" else 24))):
        raise ValueError("UNSUPPORTED_TYPED_ACTION")
    if operation=="time.pause" and hours!=0:
        raise ValueError("UNSUPPORTED_TYPED_ACTION")
    if selected_units is not None and operation not in ("military.offensive_create_selected","diplomacy.send_volunteers"):raise ValueError("SELECTED_UNITS_ONLY_FOR_SELECTED_OFFENSIVE")
    if provinces is not None and operation not in ("military.fallback_create","construction.build_railway"):raise ValueError("PROVINCES_ONLY_FOR_FALLBACK_CREATE")
    if states is not None and operation!="military.area_defense_create":raise ValueError("STATES_ONLY_FOR_AREA_DEFENSE_CREATE")
    if designer_spec is not None and operation!="equipment.create_variant":raise ValueError("DESIGNER_SPEC_ONLY_FOR_CREATE_VARIANT")
    if intel_op_spec is not None and operation!="intelligence.start_operation":raise ValueError("INTEL_OP_SPEC_ONLY_FOR_START_OPERATION")
    if invasion_spec is not None and operation not in ("military.naval_invasion_create","military.paradrop_create"):raise ValueError("INVASION_SPEC_ONLY_FOR_INVASION_OR_PARADROP")
    if send_ll_spec is not None and operation!="diplomacy.send_lend_lease":raise ValueError("SEND_LL_SPEC_ONLY_FOR_SEND_LEND_LEASE")
    if attention is not None and operation!="time.wait":raise ValueError("ATTENTION_ONLY_FOR_TIME_WAIT")
    if localization_keys is not None and operation!="localization.resolve":raise ValueError("LOCALIZATION_KEYS_ONLY_FOR_LOCALIZATION")
    if operation=="time.wait":
        if technology!=0 or unit is not None:raise ValueError("WAIT_NO_SECONDARY_OR_UNIT_PARAMETER")
        encode_wait_config(attention,1,1)
    snapshot = snapshot or observe(pid)
    if not snapshot["world"] or (operation.startswith("time.") and not snapshot["capabilities"]["time_control"]["available"]) or (operation.startswith("research.") and not snapshot["capabilities"]["research"]["available"]):
        raise ValueError("TIME_ACTION_UNAVAILABLE")
    if operation=="military.deploy" and (not snapshot.get("capabilities",{}).get("training",{}).get("deploy_available") or type(hours)is not int or not 0<=hours<1024 or type(technology)is not int or not 0<=technology<1024):
        raise ValueError("DEPLOYMENT_UNAVAILABLE_OR_INVALID_GROUP_LINE")
    if operation=="military.train" and (not snapshot.get("capabilities",{}).get("training",{}).get("start_available") or type(hours)is not int or not 0<=hours<256 or type(technology)is not int or not 1<=technology<=100000):
        raise ValueError("TRAINING_UNAVAILABLE_OR_INVALID_TEMPLATE_PROVINCE")
    if operation in ("trade.modify","trade.cancel"):
        cap="modify_available"if operation=="trade.modify"else"cancel_available"
        if (not snapshot.get("capabilities",{}).get("trade",{}).get(cap) or type(hours)is not int or not 1<=hours<=0x7fffffff or type(technology)is not int or
                (technology!=0 if operation=="trade.cancel" else not 1<=technology<=1000000)):
            raise ValueError("TRADE_MANAGE_UNAVAILABLE_OR_INVALID_CONTRACT_UNITS")
    if operation=="trade.import" and (not snapshot.get("capabilities",{}).get("trade",{}).get("import_available") or type(hours)is not int or not 1<=hours<=0x7fffffff or type(technology)is not int or not 1<=technology<=1000000):
        raise ValueError("TRADE_UNAVAILABLE_OR_INVALID_QUOTE_UNITS")
    if operation in ("events.dismiss_popup","events.accept_popup"):
        cap=snapshot["capabilities"].get("events",{})
        if not cap.get("available") or type(hours)is not int or not 1<=hours<=0x7fffffff or type(technology)is not int or technology!=0 or unit is not None:
            raise ValueError("EVENTS_DISMISS_POPUP_INVALID_INPUT")
        probe=act(host,pid,"events.observe",snapshot=snapshot)
        ev=probe.get("events",{}) if probe.get("code")=="OK" else {}
        current=observe(pid)
        if any(current.get(k)!=snapshot.get(k) for k in ("session","world","action_revision")):
            raise ValueError("NATIVE_METHOD_CONTEXT_CHANGED")
        matched=next((p for p in (ev.get("popups") or []) if isinstance(p,dict) and p.get("id")==hours),None)
        if operation=="events.accept_popup":
            if ev.get("accept_popup_available") is not True or not matched or matched.get("can_accept") is not True:
                raise ValueError("POPUP_ACCEPT_NOT_AVAILABLE")
        elif ev.get("dismiss_popup_available") is not True or not matched:
            raise ValueError("POPUP_NOT_FOUND_OR_UNAVAILABLE")
    if operation=="construction.cancel":
        if not snapshot["capabilities"].get("construction",{}).get("available") or type(hours)is not int or not 0<=hours<2048 or type(technology)is not int or not 0<=technology<=100 or unit is not None:
            raise ValueError("CONSTRUCTION_CANCEL_INVALID_INPUT")
    elif operation.startswith("events."):
        cap=snapshot["capabilities"].get("events",{})
        event_choice_override=False
        if (operation=="events.choose" and cap.get("available") and cap.get("choose_available") is False and
                type(hours)is int and type(technology)is int and 1<=hours<=0x7fffffff and 0<=technology<128):
            # A visible native event can temporarily block the time-control
            # capability bit. Re-read the event domain before allowing the
            # original option handler; never bypass the current choice check.
            probe=act(host,pid,"events.observe")
            rows=probe.get("events",{}).get("events",[]) if probe.get("code")=="OK" else []
            event_choice_override=any(e.get("id")==hours and any(o.get("index")==technology and o.get("can_select") is True for o in e.get("options",[])) for e in rows if isinstance(e,dict))
            if event_choice_override:
                snapshot=observe(pid)
                cap=snapshot["capabilities"].get("events",{})
        if not cap.get("available") or type(hours)is not int or type(technology)is not int or (hours or technology if operation=="events.observe" else (not cap.get("choose_available") and not event_choice_override) or not 1<=hours<=0x7fffffff or not 0<=technology<128):
            raise ValueError("EVENTS_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="politics.appoint_advisor" and (not snapshot["capabilities"].get("politics",{}).get("advisors_available") or type(hours)is not int or not 1<=hours<=4096 or type(technology)is not int or technology):
        raise ValueError("ADVISOR_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="politics.replace_idea":
        if not snapshot["capabilities"].get("politics",{}).get("available") or unit is not None or type(hours)is not int or not 0<=hours<32768 or type(technology)is not int or not 0<=technology<32768 or hours==technology:
            raise ValueError("POLITICS_UNAVAILABLE_OR_INVALID_INPUT")
    elif operation in ("politics.observe","politics.select_law","politics.select_idea") and (not snapshot["capabilities"].get("politics",{}).get("available") or technology or type(hours)is not int or (hours!=0 if operation=="politics.observe" else not 0<=hours<32768)):
        raise ValueError("POLITICS_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="officer_corps.unlock_grand_doctrine":
        if not snapshot["capabilities"].get("actions",{}).get("available") or not snapshot["capabilities"].get("politics",{}).get("available") or unit is not None or type(hours)is not int or not 0<=hours<1024 or type(technology)is not int or technology:
            raise ValueError("OFFICER_CORPS_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="officer_corps.unlock_sub_doctrine":
        if not snapshot["capabilities"].get("actions",{}).get("available") or not snapshot["capabilities"].get("politics",{}).get("available") or unit is not None or type(hours)is not int or hours<0 or (hours>>28)!=0 or not 0<=((hours>>20)&0xff)<64 or not 0<=((hours>>16)&0xf)<16 or not 0<=(hours&0xffff)<4096 or type(technology)is not int or technology:
            raise ValueError("OFFICER_CORPS_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="campaign.observe" and (hours or technology or not snapshot["capabilities"].get("campaign",{}).get("catalog_available")):
        raise ValueError("CAMPAIGN_CATALOG_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="campaign.load" and (not snapshot["capabilities"].get("campaign",{}).get("load_available") or not valid_slot(hours,snapshot) or technology):
        raise ValueError("CAMPAIGN_LOAD_UNAVAILABLE_OR_INVALID_SLOT")
    if operation=="campaign.save" and (not snapshot["capabilities"].get("campaign",{}).get("save_available") or not valid_slot(hours,snapshot) or technology):
        raise ValueError("CAMPAIGN_SAVE_UNAVAILABLE_OR_INVALID_SLOT")
    if operation in ("research.start","research.replace") and (not snapshot["capabilities"]["research"].get("start_available") or not 0<=hours<16 or not 1<=technology<=4096):
        raise ValueError("RESEARCH_START_UNAVAILABLE_OR_INVALID_SELECTION")
    if operation=="research.close_screen":
        if type(hours)is not int or hours!=0 or type(technology)is not int or technology!=0 or unit is not None:
            raise ValueError("RESEARCH_CLOSE_SCREEN_INVALID_INPUT")
        probe=act(host,pid,"research.observe",snapshot=snapshot)
        res=probe.get("research",{}) if probe.get("code")=="OK" else {}
        current=observe(pid)
        if any(current.get(k)!=snapshot.get(k) for k in ("session","world","action_revision")):
            raise ValueError("NATIVE_METHOD_CONTEXT_CHANGED")
        if res.get("close_screen_available") is not True or res.get("tech_screen_open") is not True:
            raise ValueError("RESEARCH_SCREEN_NOT_OPEN_OR_UNAVAILABLE")
    if operation=="research.assign_scientist":
        if (unit is not None or type(hours)is not int or not 1<=hours<=4096 or
                type(technology)is not int or not 0<=technology<=4096):
            raise ValueError("RESEARCH_SCIENTIST_ASSIGNMENT_NOT_ELIGIBLE")
        probe=act(host,pid,"research.observe",snapshot=snapshot)
        sp=(probe.get("research",{}) if probe.get("code")=="OK" else {}).get("special_projects",{})
        current=observe(pid)
        if any(current.get(k)!=snapshot.get(k) for k in ("session","world","action_revision")):
            raise ValueError("NATIVE_METHOD_CONTEXT_CHANGED")
        if sp.get("available") is not True:
            raise ValueError("RESEARCH_SCIENTIST_ASSIGNMENT_NOT_ELIGIBLE")
        facs=sp.get("facilities") if isinstance(sp.get("facilities"),list) else []
        fac=next((x for x in facs if isinstance(x,dict) and x.get("id")==hours),None)
        if not fac or fac.get("has_active_project") is True:
            raise ValueError("RESEARCH_SCIENTIST_ASSIGNMENT_NOT_ELIGIBLE")
        if technology==0:
            if int(fac.get("assigned_scientist_id") or 0)<=0:
                raise ValueError("RESEARCH_SCIENTIST_ASSIGNMENT_NOT_ELIGIBLE")
        else:
            scis=sp.get("scientists") if isinstance(sp.get("scientists"),list) else []
            sci=next((x for x in scis if isinstance(x,dict) and x.get("id")==technology),None)
            if not sci or sci.get("available") is not True or sci.get("assigned") is True:
                raise ValueError("RESEARCH_SCIENTIST_ASSIGNMENT_NOT_ELIGIBLE")
    if operation.startswith("construction."):
        cap=snapshot["capabilities"].get("construction",{})
        if not cap.get("available") or (operation=="construction.queue" and (not cap.get("queue_available") or not 1<=hours<=32768 or not 1<=technology<=65535)):
            raise ValueError("CONSTRUCTION_UNAVAILABLE_OR_INVALID_SELECTION")
    if operation.startswith("production."):
        cap=snapshot["capabilities"].get("production",{})
        if operation=="production.create" and cap.get("available") and not cap.get("create_available"):
            quote=act(host,pid,"production.observe",snapshot=snapshot)
            current=observe(pid)
            if quote.get("code")!="OK" or any(current.get(k)!=snapshot.get(k) for k in ("session","world","action_revision")) or current.get("time",{}).get("paused") is not True:raise ValueError("PRODUCTION_CREATE_QUOTE_STALE_OR_UNAVAILABLE")
            projected={"snapshot":copy.deepcopy(snapshot),"production":quote.get("production",{})}
            integrate_production_capability(projected);validate_production_create(projected,hours,technology)
            snapshot=projected["snapshot"];cap=snapshot["capabilities"].get("production",{})
        if not cap.get("available") or (operation=="production.assign" and (not cap.get("assign_available") or not 0<=hours<2048 or not 0<=technology<=15)) or (operation=="production.create" and (not cap.get("create_available") or not 0<=hours<4096 or technology!=0)) or (operation=="production.set_mio" and (unit is not None or type(hours)is not int or not 0<=hours<2048 or type(technology)is not int or (not 0<=technology<256 and technology!=0xffff))):
            raise ValueError("PRODUCTION_UNAVAILABLE_OR_INVALID_SELECTION")
    if operation=="inventory.observe" and (hours or technology or not snapshot["capabilities"].get("inventory",{}).get("available")):
        raise ValueError("INVENTORY_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="military.observe" and (hours or technology or not snapshot["capabilities"].get("military",{}).get("available")):
        raise ValueError("MILITARY_OBSERVATION_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="map.observe" and (hours or technology or unit is not None or not snapshot["capabilities"].get("military",{}).get("available")):
        raise ValueError("MAP_OBSERVATION_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="localization.resolve":
        if hours or technology or unit is not None or not snapshot["capabilities"].get("politics",{}).get("available"):
            raise ValueError("LOCALIZATION_INVALID_INPUT_OR_CAPABILITY")
        if not isinstance(localization_keys,(list,tuple)) or not localization_keys or len(localization_keys)>4096:
            raise ValueError("LOCALIZATION_KEYS_REQUIRED")
    if operation=="world.observe" and (hours or technology or unit is not None or not snapshot["capabilities"].get("politics",{}).get("available")):
        raise ValueError("WORLD_OBSERVATION_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="focus.describe" and (type(hours)is not int or not 0<=hours<32768 or technology or unit is not None or not snapshot["capabilities"].get("focus",{}).get("available")):
        raise ValueError("FOCUS_DESCRIBE_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="military.template_update":
        if (not snapshot["capabilities"].get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("training",{}).get("available") or
                unit is not None or type(hours)is not int or hours<0 or hours>0xffffffff or (hours&0xff000f00)!=0 or
                type(technology)is not int or not 0<=technology<=0x7fffffff):
            raise ValueError("TEMPLATE_UPDATE_UNAVAILABLE_OR_INVALID_INPUT")
        g=(hours>>12)&0xf;x=(hours>>4)&0xf;y=hours&0xf
        if g>1 or y>=5 or (g==0 and x>=5) or (g==1 and x>=1):
            raise ValueError("TEMPLATE_UPDATE_UNAVAILABLE_OR_INVALID_INPUT")
    if operation.startswith("focus.") and (not snapshot["capabilities"].get("focus",{}).get("available") or (operation=="focus.select" and not snapshot["capabilities"]["focus"].get("select_available"))):
        raise ValueError("FOCUS_UNAVAILABLE")
    if operation=='supply.set_motorization':
        if type(hours)is not int or not 1<=hours<=100000 or type(technology)is not int or not 0<=technology<=2 or unit is not None:raise ValueError('SUPPLY_MOTOR_INPUT_INVALID')
        catalog=require_native_method(host,pid,snapshot,operation,query='military.observe',domain='supply_nodes')
        row=next((x for x in catalog.get('nodes',[])if x.get('province')==hours),None)
        if catalog.get('available')is not True or catalog.get('complete')is not True or not row or row.get('can_set_motorization')is not True or row.get('motorization_level')==technology:raise ValueError('SUPPLY_MOTOR_NODE_UNAVAILABLE_OR_UNCHANGED')
    full_unit=0
    if operation=="military.order_options":
        if (type(hours)is not int or hours or type(technology)is not int or technology or
            not isinstance(unit,str) or not re.fullmatch('[0-9a-f]{16}',unit) or not int(unit,16) or
            not snapshot.get('capabilities',{}).get('military',{}).get('full_unit_id_actions')):raise ValueError('ORDER_OPTIONS_INPUT_INVALID')
        catalog=require_native_method(host,pid,snapshot,operation,query='military.observe',domain='ordinary_orders')
        if catalog.get('available')is not True:raise ValueError('ORDER_OPTIONS_NATIVE_UNAVAILABLE')
        full_unit=int(unit,16)
    if operation=="military.attack" and "military.attack" not in snapshot.get("capabilities",{}).get("actions",{}).get("allowed",[]):raise ValueError("MILITARY_ATTACK_UNAVAILABLE")
    if operation in ("military.redeploy","military.move","military.attack","military.cancel"):
        if not isinstance(unit,str) or not re.fullmatch(r"[0-9a-f]{16}",unit):raise ValueError("UNIT_ID_REQUIRED")
        identity=int(unit,16)
        if not identity or type(technology)is not int or (technology!=0 if operation=="military.cancel" else not 1<=technology<=100000) or not snapshot["capabilities"].get("military",{}).get("cancel_available" if operation=="military.cancel" else "orders_available" if operation=="military.redeploy" else "ordinary_orders_available"):raise ValueError("MILITARY_REDEPLOY_UNAVAILABLE_OR_INVALID_INPUT")
        if snapshot["capabilities"].get("military",{}).get("full_unit_id_actions"):
            full_unit=identity;hours=0
        else:
            if identity&0xffffffff!=0x33 or not identity>>32:raise ValueError("FULL_UNIT_ID_ACTIONS_UNAVAILABLE")
            hours=identity>>32
    if operation in ('military.offensive_delete','military.offensive_options','military.offensive_create','military.plan_enable','military.plan_disable','military.frontline_options','military.frontline_create','military.frontline_delete'):
        if (type(hours)is not int or not 1<=hours<=4096 or type(technology)is not int or not 0<=technology<=0x7fffffff or
                (technology!=0 if operation in ('military.frontline_options','military.offensive_options') else technology==0) or unit is not None):raise ValueError('FRONTLINE_INPUT_INVALID')
        require_native_method(host,pid,snapshot,operation,query='military.observe',domain='armies')
    if operation in ("military.army_leader_options","military.army_leader_assign"):
        if (type(hours)is not int or not 1<=hours<=4096 or type(technology)is not int or not 0<=technology<=4096 or
                operation=="military.army_leader_options" and technology!=0 or unit is not None):raise ValueError('ARMY_LEADER_INPUT_INVALID')
        require_native_method(host,pid,snapshot,operation,query='military.observe',domain='armies')
    if operation in ("military.army_create_all","military.army_split_half","military.leader_promote","military.army_group_create","military.army_group_assign","military.army_group_leader_assign"):
        if type(hours) is not int or type(technology) is not int or unit is not None:
            raise ValueError('ARMY_ORG_INPUT_INVALID')
        bad_h = (hours != 0) if operation == "military.army_create_all" else not (1 <= hours <= 4096)
        bad_t = (not (0 <= technology <= 4096)) if operation in ("military.army_group_assign", "military.army_group_leader_assign") else (technology != 0)
        if bad_h or bad_t:
            raise ValueError('ARMY_ORG_INPUT_INVALID')
        require_native_method(host,pid,snapshot,operation,query='military.observe',domain='armies')
    if operation=="military.army_training":
        if type(hours)is not int or not 1<=hours<=4096 or type(technology)is not int or technology not in (0,1) or unit is not None:raise ValueError('ARMY_TRAINING_INPUT_INVALID')
        require_native_method(host,pid,snapshot,operation,query='military.observe',domain='armies')
    if operation=="military.leader_recruit":
        if type(hours)is not int or hours not in (1,2) or type(technology)is not int or technology!=0 or unit is not None:
            raise ValueError('LEADER_RECRUIT_INPUT_INVALID')
        require_native_method(host,pid,snapshot,operation,query='military.observe',domain='armies')
    if operation in ("military.unit_disband","military.unit_change_template"):
        if (type(hours)is not int or hours!=0 or type(technology)is not int or
                (technology!=0 if operation=="military.unit_disband" else not 0<=technology<256) or
                not isinstance(unit,str) or not re.fullmatch(r"[0-9a-f]{16}",unit) or not int(unit,16) or
                not snapshot.get('capabilities',{}).get('military',{}).get('full_unit_id_actions')):
            raise ValueError('MILITARY_EXTRA_UNIT_INPUT_INVALID')
        require_native_method(host,pid,snapshot,operation,query='military.observe',domain='armies')
        full_unit=int(unit,16)
    if operation=="military.fallback_create":
        if (type(hours)is not int or not 1<=hours<=4096 or type(technology)is not int or technology!=0 or unit is not None or
                not isinstance(provinces,list) or not 1<=len(provinces)<=256 or
                any(type(p)is not int or not 1<=p<=100000 for p in provinces)):
            raise ValueError('FALLBACK_CREATE_INPUT_INVALID')
        require_native_method(host,pid,snapshot,operation,query='military.observe',domain='armies')
    if operation=="military.area_defense_create":
        if (type(hours)is not int or not 1<=hours<=4096 or type(technology)is not int or (technology&~0x1fe)!=0 or unit is not None or
                not isinstance(states,list) or not 1<=len(states)<=256 or
                any(type(s)is not int or not 1<=s<=32767 for s in states)):
            raise ValueError('AREA_DEFENSE_CREATE_INPUT_INVALID')
        require_native_method(host,pid,snapshot,operation,query='military.observe',domain='armies')
    if operation=="military.offensive_create_selected":
        if type(hours)is not int or not 1<=hours<=4096 or type(technology)is not int or not 1<=technology<=4096 or unit is not None:raise ValueError("OFFENSIVE_SELECTED_INPUT_INVALID")
        encode_offensive_selection(selected_units,1,1,1,1,hours,technology)
        catalog=require_native_method(host,pid,snapshot,operation,query="military.observe",domain="armies")
        target=next((x for x in catalog.get('targets',[])if x.get('index')==hours),None)
        if not target or not set(selected_units)<=set(target.get('members',[])):raise ValueError("OFFENSIVE_SELECTED_CURRENT_ARMY_REQUIRED")
    if operation=="military.plan_assign":
        if (type(hours)is not int or hours or type(technology)is not int or not 1<=technology<=2147483647 or
                not isinstance(unit,str) or not re.fullmatch('[0-9a-f]{16}',unit) or not int(unit,16) or
                not snapshot.get('capabilities',{}).get('military',{}).get('full_unit_id_actions')):raise ValueError('PLAN_ASSIGN_INPUT_INVALID')
        require_native_method(host,pid,snapshot,operation,query='military.observe',domain='armies');full_unit=int(unit,16)
    if operation=="military.army_assign":
        if (type(hours)is not int or hours!=0 or type(technology)is not int or not 1<=technology<=4096 or
                not isinstance(unit,str) or not re.fullmatch('[0-9a-f]{16}',unit) or not int(unit,16) or
                not snapshot.get('capabilities',{}).get('military',{}).get('full_unit_id_actions')):raise ValueError('ARMY_ASSIGN_INPUT_INVALID')
        require_native_method(host,pid,snapshot,operation,query='military.observe',domain='armies')
        full_unit=int(unit,16)
    if operation in ("military.army_create","military.exercise"):
        cap=snapshot.get("capabilities",{}).get("military",{})
        if not cap.get("exercise_available") or not cap.get("full_unit_id_actions") or type(hours)is not int or hours!=0 or type(technology)is not int or (technology!=0 if operation=="military.army_create" else technology not in (0,1)):
            raise ValueError("EXERCISE_UNAVAILABLE_OR_INVALID_INPUT")
        if not isinstance(unit,str) or not re.fullmatch(r"[0-9a-f]{16}",unit) or not int(unit,16):raise ValueError("FULL_UNIT_ID_REQUIRED")
        full_unit=int(unit,16)
    if operation in ("diplomacy.improve_relations","diplomacy.stop_improving"):
        if type(hours)is not int or not 1<=hours<=32767 or type(technology)is not int or technology or unit is not None:
            raise ValueError("DIPLOMACY_TARGET_OR_CAPABILITY_UNAVAILABLE")
        dip_cap=snapshot.get("capabilities",{}).get("diplomacy",{})
        if not dip_cap.get("stop_available" if operation=="diplomacy.stop_improving" else "improve_available"):
            if not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not dip_cap.get("available"):
                raise ValueError("DIPLOMACY_TARGET_OR_CAPABILITY_UNAVAILABLE")
            require_native_method(host,pid,snapshot,operation)
    if operation=="diplomacy.request_military_access":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("diplomacy",{}).get("available") or
                type(hours)is not int or not 1<=hours<=32767 or type(technology)is not int or technology or unit is not None):
            raise ValueError("MILITARY_ACCESS_INVALID_INPUT_OR_CAPABILITY")
        require_native_method(host,pid,snapshot,operation)
    if operation in ("diplomacy.send_attache","diplomacy.request_market_access"):
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("diplomacy",{}).get("available") or
                type(hours)is not int or not 1<=hours<=32767 or type(technology)is not int or technology not in (0,1) or unit is not None):
            raise ValueError("DIPLOMACY_ATTACHE_OR_MARKET_ACCESS_INVALID_INPUT")
        require_native_method(host,pid,snapshot,operation)
    if operation=="diplomacy.request_lend_lease":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("diplomacy",{}).get("available") or
                type(hours)is not int or not 1<=hours<=32767 or type(technology)is not int or not 0<=technology<=1024 or unit is not None):
            raise ValueError("LEND_LEASE_REQUEST_INVALID_INPUT")
        require_native_method(host,pid,snapshot,operation)
    if operation=="market.observe":
        if hours or technology or unit is not None or not snapshot.get("capabilities",{}).get("politics",{}).get("available"):
            raise ValueError("MARKET_OBSERVATION_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="market.purchase":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("diplomacy",{}).get("available") or
                type(hours)is not int or not 1<=hours<=256 or type(technology)is not int or not 0<=technology<=0xffffffff or
                ((technology>>24)&0xff)>15 or unit is not None):
            raise ValueError("MARKET_PURCHASE_INVALID_INPUT")
        require_native_method(host,pid,snapshot,operation)
    if operation=="equipment.designer_observe":
        if hours or technology or unit is not None or not snapshot.get("capabilities",{}).get("production",{}).get("available"):
            raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
    designer_spec_text=None
    if operation=="equipment.create_variant":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("production",{}).get("available") or
                type(hours)is not int or hours not in (0,1) or type(technology)is not int or technology!=0 or unit is not None):
            raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
        designer_spec_text=encode_designer_spec(designer_spec)
    if operation=="occupation.observe":
        if hours or technology or unit is not None or not snapshot.get("capabilities",{}).get("politics",{}).get("available"):
            raise ValueError("OCCUPATION_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="occupation.set_law":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                type(hours)is not int or not 0<=hours<=32767 or type(technology)is not int or
                (not 0<=technology<=63 and technology!=0xffff) or unit is not None):
            raise ValueError("OCCUPATION_SET_LAW_INVALID_INPUT")
    if operation=="occupation.set_garrison_template":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                type(hours)is not int or not 0<=hours<=32767 or type(technology)is not int or
                (not 0<=technology<=255 and technology!=0xffff) or unit is not None):
            raise ValueError("OCCUPATION_SET_TEMPLATE_INVALID_INPUT")
    if operation=="mio.observe":
        if hours or technology or unit is not None or not snapshot.get("capabilities",{}).get("production",{}).get("available"):
            raise ValueError("MIO_TRAITS_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="mio.unlock_trait":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("production",{}).get("available") or
                type(hours)is not int or not 0<=hours<=255 or type(technology)is not int or not 0<=technology<=63 or unit is not None):
            raise ValueError("MIO_UNLOCK_TRAIT_INVALID_INPUT")
    if operation=="research.start_special_project":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("research",{}).get("available") or
                type(hours)is not int or not 1<=hours<=0x7fffffff or type(technology)is not int or not 0<=technology<=255 or unit is not None):
            raise ValueError("SPECIAL_PROJECT_START_INVALID_INPUT")
    if operation=="intelligence.observe":
        if hours or technology or unit is not None or not snapshot.get("capabilities",{}).get("politics",{}).get("available"):
            raise ValueError("INTELLIGENCE_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="intelligence.create_agency":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                hours or technology or unit is not None):
            raise ValueError("INTELLIGENCE_CREATE_AGENCY_INVALID_INPUT")
    if operation=="intelligence.upgrade_agency":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                type(hours)is not int or not 1<=hours<=64 or technology or unit is not None):
            raise ValueError("INTELLIGENCE_UPGRADE_INVALID_INPUT")
    if operation=="intelligence.recruit_operative":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                type(hours)is not int or not 0<=hours<=15 or technology or unit is not None):
            raise ValueError("INTELLIGENCE_RECRUIT_INVALID_INPUT")
    if operation=="intelligence.assign_operative_mission":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                type(hours)is not int or hours or type(technology)is not int or not 0<=technology<=0xffffffff or
                ((technology>>24)&0xff)>8 or not isinstance(unit,str) or not re.fullmatch(r"[0-9a-f]{16}",unit) or not int(unit,16)):
            raise ValueError("INTELLIGENCE_MISSION_INVALID_INPUT")
        full_unit=int(unit,16)
    intel_op_spec_text=None
    if operation=="intelligence.start_operation":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                hours or technology or unit is not None):
            raise ValueError("INTEL_OPERATION_SPEC_INVALID")
        intel_op_spec_text=encode_intel_operation_spec(intel_op_spec)
    invasion_spec_text=None
    if operation in ("military.naval_invasion_create","military.paradrop_create"):
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("military",{}).get("available") or
                type(hours)is not int or not 1<=hours<=4096 or type(technology)is not int or not 1<=technology<=100000 or unit is not None):
            raise ValueError("INVASION_OR_PARADROP_SPEC_INVALID")
        invasion_spec_text=encode_invasion_spec(invasion_spec,is_paradrop=(operation=="military.paradrop_create"))
    if operation=="politics.change_subject_autonomy":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                type(hours)is not int or not 1<=hours<=32767 or type(technology)is not int or technology not in (0,1) or unit is not None):
            raise ValueError("AUTONOMY_CHANGE_INVALID_INPUT")
    if operation in ("intelligence.set_decryption","intelligence.activate_decryption"):
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                type(hours)is not int or not 1<=hours<=32767 or type(technology)is not int or
                (technology not in (0,1) if operation=="intelligence.set_decryption" else technology!=0) or unit is not None):
            raise ValueError("CRYPTOLOGY_INVALID_INPUT")
    if operation in ("air.training","air.assign_region","air.mission_enable","air.mission_disable","air.region_options"):
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or
                not snapshot.get("capabilities",{}).get("military",{}).get("full_unit_id_actions") or
                type(hours)is not int or hours or type(technology)is not int or
                (technology not in (0,1) if operation=="air.training" else not 0<=technology<4096 if operation=="air.assign_region" else (technology<=0 or (technology&(technology-1))!=0 or (technology&~0x3f7ff)!=0) if operation in ("air.mission_enable","air.mission_disable") else technology!=0) or
                not isinstance(unit,str) or not re.fullmatch(r"[0-9a-f]{16}",unit) or not int(unit,16)):
            raise ValueError("AIR_TRAINING_INVALID_INPUT_OR_CAPABILITY")
        require_native_method(host,pid,snapshot,operation,query="military.observe",domain="air")
        full_unit=int(unit,16)
    if operation in ("navy.fleet_region_options","navy.add_fleet_region","navy.set_mission","navy.return_home","navy.set_engagement","navy.set_repair_mode","navy.refit_ship"):
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("military",{}).get("full_unit_id_actions") or
                type(hours)is not int or hours or type(technology)is not int or
                (not 1<=technology<4096 if operation=="navy.add_fleet_region" else
                 not 0<=technology<=9 if operation=="navy.set_mission" else
                 not 0<=technology<=4 if operation=="navy.set_engagement" else
                 (technology<0 or (technology&~0xffff)!=0 or (technology&0xff)>3 or ((technology>>8)&0xff)>1) if operation=="navy.set_repair_mode" else
                 (not 0<=technology<=0xffffffff or (technology&0xffff)>=4096) if operation=="navy.refit_ship" else
                 technology!=0) or
                not isinstance(unit,str) or not re.fullmatch(r"[0-9a-f]{16}",unit) or not int(unit,16)):
            raise ValueError("NAVY_INVALID_INPUT_OR_CAPABILITY")
        require_native_method(host,pid,snapshot,operation,query="military.observe",domain="navy")
        full_unit=int(unit,16)
    if operation in ("air.rebase_wing","air.disband_wing"):
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("military",{}).get("full_unit_id_actions") or
                type(hours)is not int or hours or type(technology)is not int or
                (not 0<=technology<=32768 if operation=="air.rebase_wing" else technology!=0) or
                not isinstance(unit,str) or not re.fullmatch(r"[0-9a-f]{16}",unit) or not int(unit,16)):
            raise ValueError("AIR_LIFECYCLE_INVALID_INPUT")
        require_native_method(host,pid,snapshot,operation,query="military.observe",domain="air")
        full_unit=int(unit,16)
    if operation=="air.deploy_wing":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("military",{}).get("available") or
                type(hours)is not int or not 1<=hours<=32768 or type(technology)is not int or not 0<=technology<=0xffffffff or (technology&0xffff)>=4096 or unit is not None):
            raise ValueError("AIR_LIFECYCLE_INVALID_INPUT")
    if operation in ("military.activate_ability","military.cancel_training","military.template_duplicate","military.leader_learn_trait"):
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("military",{}).get("available") or
                type(hours)is not int or type(technology)is not int or unit is not None or
                ((not 1<=hours<=4096 or not 0<=technology<=0x1ffff) if operation=="military.activate_ability" else
                 (not 0<=hours<1024 or not 0<=technology<=1024) if operation=="military.cancel_training" else
                 (not 0<=hours<256 or technology!=0) if operation=="military.template_duplicate" else
                 (not 1<=hours<=4096 or not 0<=technology<256))):
            raise ValueError("PLAN1_MILITARY_INVALID_INPUT")
    if operation in ("production.swap_variant","production.set_conversion","production.create_naval","production.assign_dockyards"):
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("production",{}).get("available") or
                type(hours)is not int or type(technology)is not int or unit is not None or
                ((not 0<=hours<2048 or not 0<=technology<4096) if operation=="production.swap_variant" else
                 (not 0<=hours<2048 or technology not in (0,1)) if operation=="production.set_conversion" else
                 (not 0<=hours<4096 or technology!=0) if operation=="production.create_naval" else
                 (not 0<=hours<2048 or not 0<=technology<=15))):
            raise ValueError("PLAN1_PRODUCTION_INVALID_INPUT")
    if operation=="mio.set_policy":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("production",{}).get("available") or
                type(hours)is not int or not 0<=hours<256 or type(technology)is not int or (not 0<=technology<64 and technology!=0xffff) or unit is not None):
            raise ValueError("MIO_SET_POLICY_INVALID_INPUT")
    if operation=="construction.queue_province":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("construction",{}).get("available") or
                type(hours)is not int or not 1<=hours<=100000 or type(technology)is not int or not 1<=technology<=65535 or unit is not None):
            raise ValueError("CONSTRUCTION_PROVINCE_INVALID_INPUT")
    if operation=="construction.build_railway":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("construction",{}).get("available") or
                type(hours)is not int or not 1<=hours<=5 or type(technology)is not int or technology!=0 or unit is not None or
                not isinstance(provinces,list) or not 2<=len(provinces)<=256 or any(type(p)is not int or not 1<=p<=100000 for p in provinces)):
            raise ValueError("CONSTRUCTION_RAILWAY_INVALID_INPUT")
    volunteers_spec_text=None
    send_ll_spec_text=None
    if operation=="diplomacy.faction_action":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                type(hours)is not int or not 0<=hours<=32767 or type(technology)is not int or not 0<=technology<15 or unit is not None):
            raise ValueError("DIPLOMACY_FACTION_ACTION_INVALID_INPUT")
    if operation=="diplomacy.send_volunteers":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                type(hours)is not int or not 1<=hours<=32767 or type(technology)is not int or technology not in (0,1) or unit is not None):
            raise ValueError("DIPLOMACY_VOLUNTEERS_INVALID_INPUT")
        if selected_units is not None:
            volunteers_spec_text=encode_volunteers_spec(selected_units)
    if operation=="diplomacy.recall_volunteers":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                type(hours)is not int or not 1<=hours<=32767 or type(technology)is not int or technology!=0 or unit is not None):
            raise ValueError("DIPLOMACY_VOLUNTEERS_INVALID_INPUT")
    if operation=="diplomacy.send_lend_lease":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                type(hours)is not int or not 1<=hours<=32767 or type(technology)is not int or technology!=0 or unit is not None):
            raise ValueError("SEND_LEND_LEASE_SPEC_INVALID")
        send_ll_spec_text=encode_send_ll_spec(send_ll_spec)
    if operation=="market.sell":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                type(hours)is not int or not 0<=hours<4096 or type(technology)is not int or not 0<=technology<=0xffffffff or unit is not None):
            raise ValueError("MARKET_SELL_INVALID_INPUT")
    if operation=="politics.release_nation":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                type(hours)is not int or not 1<=hours<=32767 or type(technology)is not int or not 0<=technology<=7 or unit is not None):
            raise ValueError("RELEASE_NATION_INVALID_INPUT")
    if operation=="intelligence.become_spymaster":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                hours or technology or unit is not None):
            raise ValueError("INTELLIGENCE_SPYMASTER_INVALID_INPUT")
    if operation in ("peace.select_take_state","peace.select_puppet","peace.select_action","peace.submit","peace.done","peace.pass"):
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or unit is not None or type(hours)is not int or type(technology)is not int or
            (not 1<=hours<=32767 or not 1<=technology<=100000 if operation in ("peace.select_take_state","peace.select_puppet") else (hours<=0 or not 0<=technology<=4) if operation=="peace.select_action" else hours!=0 or technology!=0)):
            raise ValueError("PEACE_INPUT_INVALID")
        peace=require_native_method(host,pid,snapshot,operation,query="politics.observe",domain="peace")
        if peace.get("available") is not True or peace.get("pending") is not True or peace.get("complete") is not True or peace.get("can_act") is not True:raise ValueError("PEACE_CONTEXT_UNAVAILABLE")
        if operation=="peace.select_take_state" and not any(x.get("type")=="take_state" and x.get("target_country")==hours and x.get("state_id")==technology and x.get("selectable") is True and x.get("already_selected") is False for x in peace.get("options",[])):raise ValueError("PEACE_OPTION_NOT_NATIVE_ELIGIBLE")
        if operation=="peace.select_puppet" and not any(x.get("type")=="puppet" and x.get("target_country")==hours and x.get("state_id")==technology and x.get("selectable") is True and x.get("already_selected") is False for x in peace.get("options",[])):raise ValueError("PEACE_OPTION_NOT_NATIVE_ELIGIBLE")
        if operation=="peace.submit" and peace.get("can_submit") is not True:raise ValueError("PEACE_SUBMIT_NOT_AVAILABLE")
        if operation=="peace.done" and peace.get("can_done") is not True:raise ValueError("PEACE_DONE_NOT_AVAILABLE")
    if operation in ("decisions.describe","decisions.select"):
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("politics",{}).get("available") or
                type(hours)is not int or not 1<=hours<=32768 or type(technology)is not int or technology or unit is not None):raise ValueError("DECISION_INVALID_INPUT_OR_CAPABILITY")
        require_native_method(host,pid,snapshot,operation,query="politics.observe",domain="decisions")
    if operation in ("diplomacy.declaration_options","diplomacy.declare_war"):
        if not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("diplomacy",{}).get("available") or unit is not None or type(hours)is not int or not 1<=hours<=32767 or type(technology)is not int or (technology!=0 if operation=="diplomacy.declaration_options" else not 1<=technology<=1024):raise ValueError("DECLARATION_INPUT_INVALID")
        require_native_method(host,pid,snapshot,operation)
    if operation in ("diplomacy.justification_options","diplomacy.justify_state","diplomacy.cancel_justification"):
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("diplomacy",{}).get("available") or
                type(hours)is not int or not 1<=hours<=32767 or type(technology)is not int or (not 1<=technology<=100000 if operation=="diplomacy.justify_state" else technology!=0) or unit is not None):raise ValueError("WAR_JUSTIFICATION_INVALID_INPUT_OR_CAPABILITY")
        require_native_method(host,pid,snapshot,operation)
    if operation=="diplomacy.call_ally":
        if (not snapshot.get("capabilities",{}).get("actions",{}).get("available") or not snapshot.get("capabilities",{}).get("diplomacy",{}).get("available") or
                type(hours)is not int or not 1<=hours<=32767 or type(technology)is not int or not 1<=technology<=32767 or hours==technology or unit is not None):
            raise ValueError("CALL_ALLY_INVALID_INPUT_OR_CAPABILITY")
        require_native_method(host,pid,snapshot,operation,query="politics.observe",domain="diplomacy")
    instance = int(snapshot["session"]["id"].split("-")[1],16)
    if operation=="time.wait":
        catalog=require_native_method(host,pid,snapshot,"time.wait",query="research.observe",domain="time_wait")
        if catalog.get("config_version")!=1 or catalog.get("max_watches")!=128:raise ValueError("WAIT_CONFIG_VERSION_UNAVAILABLE")
        validate_wait_watch_capabilities(attention,catalog)
        if hours>catalog.get("max_hours",24):raise ValueError("WAIT_INTERVAL_UNSUPPORTED_BY_NATIVE_BUILD")
    request_id = time.time_ns()
    opcode={"events.accept_popup":95,"construction.cancel":96,"military.unit_disband":97,"military.unit_change_template":98,"military.fallback_create":99,"military.area_defense_create":100,"diplomacy.send_attache":101,"diplomacy.request_market_access":102,"diplomacy.request_lend_lease":103,"market.observe":104,"market.purchase":105,"equipment.designer_observe":106,"equipment.create_variant":107,"occupation.observe":108,"occupation.set_law":109,"occupation.set_garrison_template":110,"mio.observe":111,"mio.unlock_trait":112,"research.start_special_project":113,"peace.select_puppet":114,"intelligence.observe":115,"intelligence.create_agency":116,"intelligence.upgrade_agency":117,"intelligence.recruit_operative":118,"intelligence.assign_operative_mission":119,"intelligence.start_operation":120,"military.naval_invasion_create":121,"military.paradrop_create":122,"peace.select_action":123,"politics.change_subject_autonomy":124,"intelligence.set_decryption":125,"intelligence.activate_decryption":126,"military.activate_ability":127,"military.cancel_training":128,"military.template_duplicate":129,"military.leader_learn_trait":130,"production.swap_variant":131,"production.set_conversion":132,"mio.set_policy":133,"navy.set_engagement":134,"navy.set_repair_mode":135,"production.create_naval":136,"production.assign_dockyards":137,"navy.refit_ship":138,"air.deploy_wing":139,"air.rebase_wing":140,"air.disband_wing":141,"construction.queue_province":142,"construction.build_railway":143,"diplomacy.faction_action":144,"diplomacy.send_volunteers":145,"diplomacy.recall_volunteers":146,"diplomacy.send_lend_lease":147,"market.sell":148,"politics.release_nation":149,"intelligence.become_spymaster":150,"peace.pass":151,"localization.resolve":91,"diplomacy.call_ally":92,"focus.describe":93,"world.observe":94,"map.observe":90,"military.leader_recruit":89,"research.assign_scientist":88,"military.army_create_all":82,"military.army_split_half":83,"military.leader_promote":84,"military.army_group_create":85,"military.army_group_assign":86,"military.army_group_leader_assign":87,"military.template_update":81,"politics.select_idea":76,"politics.replace_idea":77,"officer_corps.unlock_grand_doctrine":78,"officer_corps.unlock_sub_doctrine":79,"production.set_mio":80,"research.close_screen":74,"events.dismiss_popup":75,"peace.select_take_state":70,"peace.submit":71,"peace.done":72,"supply.set_motorization":68,"military.order_options":67,"military.offensive_create_selected":66,"diplomacy.declaration_options":64,"diplomacy.declare_war":65,"military.plan_assign":63,"diplomacy.cancel_justification":62,"military.offensive_delete":61,"military.offensive_options":59,"military.offensive_create":60,"military.plan_enable":57,"military.plan_disable":58,"military.frontline_options":54,"military.frontline_create":55,"military.frontline_delete":56,"military.army_leader_options":52,"military.army_leader_assign":53,"military.army_training":51,"military.army_assign":50,"time.wait":49,"time.pause":1,"time.advance":2,"research.observe":3,"research.start":4,"research.replace":73,"construction.observe":5,"construction.queue":6,"production.observe":7,"production.assign":8,"production.create":9,"focus.observe":10,"focus.select":11,"military.observe":12,"military.redeploy":13,"inventory.observe":14,"campaign.save":15,"campaign.load":16,"military.move":17,"military.attack":18,"military.cancel":19,"politics.observe":20,"politics.select_law":21,"campaign.observe":22,"events.observe":23,"events.choose":24,"politics.appoint_advisor":25,"trade.import":26,"trade.modify":27,"trade.cancel":28,"military.train":29,"military.deploy":30,"military.army_create":31,"military.exercise":32,"diplomacy.improve_relations":33,"diplomacy.stop_improving":34,"diplomacy.request_military_access":35,"air.training":36,"air.assign_region":37,"air.mission_enable":38,"air.mission_disable":39,"air.region_options":40,"navy.add_fleet_region":41,"navy.set_mission":42,"navy.return_home":44,"navy.fleet_region_options":43,"decisions.describe":45,"decisions.select":46,"diplomacy.justification_options":47,"diplomacy.justify_state":48}[operation]
    wire_hours=(((hours&0xffff)<<16)|(technology&0xffff))if operation in("politics.replace_idea","production.set_mio")else hours
    wire_tech=0 if operation in("politics.replace_idea","production.set_mio")else technology
    payload = UNIT_REQUEST.pack(0x31414348,2,72,opcode,request_id,instance,snapshot["world"]["incarnation"],snapshot["action_revision"],ticks()+119000,0,wire_tech,full_unit) if full_unit else REQUEST.pack(0x31414348, 1, 64, opcode, request_id, instance, snapshot["world"]["incarnation"], snapshot["action_revision"], ticks()+119000, wire_hours, wire_tech)
    if operation=="time.wait":
        config=encode_wait_config(attention,request_id,snapshot["world"]["incarnation"])
        path=Path(host)/"reports"/("wait-"+str(pid)+"-"+format(request_id,"016x")+".config")
        with path.open('xb') as f:f.write(config)
    if operation=="military.offensive_create_selected":
        selection=encode_offensive_selection(selected_units,request_id,instance,snapshot["world"]["incarnation"],snapshot["action_revision"],hours,technology)
        path=Path(host)/"reports"/("offensive-"+str(pid)+"-"+format(request_id,"016x")+".selection")
        with path.open('xb')as file:file.write(selection)
    if operation=="military.fallback_create":
        fb_path=Path(host)/"reports"/("fallback-"+str(pid)+"-"+format(request_id,"016x")+".provinces")
        fb_path.write_text("\n".join(str(int(p)) for p in provinces)+"\n",encoding="ascii")
    if operation=="military.area_defense_create":
        ad_path=Path(host)/"reports"/("areadef-"+str(pid)+"-"+format(request_id,"016x")+".states")
        ad_path.write_text("\n".join(str(int(s)) for s in states)+"\n",encoding="ascii")
    if operation=="localization.resolve":
        loc_req=Path(host)/"reports"/("localize-"+str(pid)+"-"+format(request_id,"016x")+".request")
        loc_lines=[str(k).strip() for k in (localization_keys or []) if isinstance(k,str) and str(k).strip()]
        loc_req.write_text("\n".join(loc_lines)+("\n" if loc_lines else ""),encoding="utf-8")
    if operation=="equipment.create_variant" and designer_spec_text is not None:
        ds_path=Path(host)/"reports"/("designer-"+str(pid)+"-"+format(request_id,"016x")+".spec")
        ds_path.write_text(designer_spec_text,encoding="ascii")
    if operation=="intelligence.start_operation" and intel_op_spec_text is not None:
        io_path=Path(host)/"reports"/("intel-op-"+str(pid)+"-"+format(request_id,"016x")+".spec")
        io_path.write_text(intel_op_spec_text,encoding="ascii")
    if operation in ("military.naval_invasion_create","military.paradrop_create") and invasion_spec_text is not None:
        inv_pref="paradrop" if operation=="military.paradrop_create" else "invasion"
        inv_path=Path(host)/"reports"/(inv_pref+"-"+str(pid)+"-"+format(request_id,"016x")+".spec")
        inv_path.write_text(invasion_spec_text,encoding="ascii")
    if operation=="construction.build_railway":
        rw_path=Path(host)/"reports"/("railway-"+str(pid)+"-"+format(request_id,"016x")+".provinces")
        rw_path.write_text("\n".join(str(int(p)) for p in provinces)+"\n",encoding="ascii")
    if operation=="diplomacy.send_volunteers" and volunteers_spec_text is not None:
        vl_path=Path(host)/"reports"/("volunteers-"+str(pid)+"-"+format(request_id,"016x")+".spec")
        vl_path.write_text(volunteers_spec_text,encoding="ascii")
    if operation=="diplomacy.send_lend_lease" and send_ll_spec_text is not None:
        ll_path=Path(host)/"reports"/("send-ll-"+str(pid)+"-"+format(request_id,"016x")+".spec")
        ll_path.write_text(send_ll_spec_text,encoding="ascii")
    if on_request is not None:
        on_request(dict(request_id=str(request_id),operation=operation,pid=pid,instance=format(instance,"016x"),world=snapshot["world"]["incarnation"],action_revision=snapshot["action_revision"],request_hex=payload.hex(),phase="prepared_before_exchange",**({"selection_config_hex":selection.hex()}if operation=="military.offensive_create_selected"else {}),**({"wait_config_hex":config.hex()} if operation=="time.wait" else {})))
    result=exchange(host, pid, payload)
    # Some native builds transiently reject the legacy AA_ADVANCE entry gate
    # while a world is in combat or a newer context binding is unavailable.
    # The guarded native wait path is the same natural-time operation with
    # explicit attention semantics; retry only after this concrete rejection,
    # with a fresh snapshot and a new request id.
    if operation=="time.advance" and result.get("code")=="CONTEXT_UNAVAILABLE":
        fresh=observe(pid)
        waited=act(host,pid,"time.wait",hours,snapshot=fresh,technology=technology,attention=attention,on_request=on_request)
        waited["fallback_from"]="time.advance"
        waited["fallback_reason"]="CONTEXT_UNAVAILABLE"
        return waited
    if operation in ("time.advance","time.wait") and result["code"] in ("OK","EVENT_REQUIRED","ATTENTION_REQUIRED","PEACE_REQUIRED") and result["status"] in ("completed","rejected"):
        result["post_time_frame"]=wait_post_time_frame(pid,snapshot,result,max_hours=hours)
    if operation=="time.wait" and result['code'] in ('OK','EVENT_REQUIRED','ATTENTION_REQUIRED','PEACE_REQUIRED'):
        path=Path(result['receipt_path']).with_name('wait-'+str(pid)+'-'+format(request_id,'016x')+'.json')
        detail=json.loads(path.read_text(encoding='utf-8'))
        result['wait']=validate_wait_receipt(detail,result,hours,attention,catalog)
    if operation in ("occupation.observe","mio.observe","intelligence.observe","equipment.designer_observe","market.observe","localization.resolve","focus.describe","world.observe","map.observe","military.order_options","research.observe","construction.observe","production.observe","focus.observe","military.observe","inventory.observe","politics.observe","campaign.observe","events.observe","air.region_options","navy.fleet_region_options","decisions.describe","diplomacy.declaration_options","diplomacy.justification_options","military.army_leader_options","military.frontline_options","military.offensive_options") and result["code"]=="OK":
        prefix="designer" if operation=="equipment.designer_observe" else ("localize" if operation=="localization.resolve" else operation.split(".")[0])
        dest_key="designer" if operation=="equipment.designer_observe" else operation.split(".")[0]
        path=Path(result["receipt_path"]).with_name(prefix+"-"+str(pid)+"-"+format(request_id,"016x")+".json")
        for attempt in range(200):
            try:
                result[dest_key]=json.loads(path.read_text(encoding="utf-8"));break
            except (PermissionError,FileNotFoundError):time.sleep(.01)
        else:raise TimeoutError("RESEARCH_RESULT_UNREADABLE id="+str(request_id))
    if operation=="equipment.create_variant":
        dres_path=Path(result["receipt_path"]).with_name("designer-created-"+str(pid)+"-"+format(request_id,"016x")+".json")
        for attempt in range(20):
            try:
                if dres_path.is_file():
                    result["designer_result"]=json.loads(dres_path.read_text(encoding="utf-8"));break
            except (PermissionError,FileNotFoundError):time.sleep(.01)
    if operation=="politics.observe" and result.get('code')=='OK' and isinstance(result.get('politics',{}).get('peace'),dict):
        result['politics']['peace']['context']={k:snapshot[k] for k in ('session','world','action_revision')}
    if operation=="military.order_options" and result.get('code')=='OK':
        result['military']['context']={k:snapshot[k]for k in ('session','world','action_revision')}
        validate_order_quote(result['military'],snapshot,unit)
    if operation=="air.region_options" and result.get("code")=="OK":
        result["air"]["context"]={k:snapshot[k] for k in ("session","world","action_revision")}
    if operation=="navy.fleet_region_options" and result.get("code")=="OK":
        result["navy"]["context"]={k:snapshot[k] for k in ("session","world","action_revision")}
    if operation in ("military.frontline_options","military.offensive_options") and result.get("code")=="OK":result["military"]["context"]={k:snapshot[k]for k in ("session","world","action_revision")}
    if operation=="military.army_leader_options" and result.get("code")=="OK":
        result['military']['context']={k:snapshot[k]for k in ('session','world','action_revision')}
        result['military'].update(ui_exact_parity_verified=False,cooldown_observation_available=False,native_original_check_applied=True)
    if operation=="decisions.describe" and result.get("code")=="OK":result["decisions"]["context"]={k:snapshot[k] for k in ("session","world","action_revision")}
    if operation=="military.cancel" and result.get("status")=="completed" and result.get("code")=="OK":result["completion_scope"]="goal_current_no_destination_observed_not_combat_exit"
    if operation=="decisions.select":result["completion_scope"]="original_command_executed_not_all_script_effects_verified"
    if operation in ("diplomacy.justification_options","diplomacy.declaration_options") and result.get("code")=="OK":result["diplomacy"]["context"]={k:snapshot[k] for k in ("session","world","action_revision")}
    if operation=="diplomacy.cancel_justification" and result.get("code")=="OK" and result.get("status")=="completed":result["completion_scope"]="native_preparation_removed_not_finished_goal"
    if operation=="diplomacy.declare_war" and result.get("status")=="completed" and result.get("code")=="OK":result["completion_scope"]="native_bilateral_war_started_not_territorial_victory"
    if operation=="diplomacy.justify_state":result["completion_scope"]="native_justification_started_not_finished_goal_or_war_declaration"
    if operation=="navy.return_home":result["completion_scope"]="original_home_route_observed_not_arrival"
    if operation=="navy.set_mission":result["completion_scope"]="mission_type_observed_not_patrol_success"
    if operation=="diplomacy.request_military_access":
        result["completion_scope"]="original_request_processed_not_permission_granted"
    return result

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Typed native game operations; no console, scripts or visual input")
    parser.add_argument("--host", type=Path, required=True)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("operation", choices=("events.accept_popup","construction.cancel","military.unit_disband","military.unit_change_template","military.fallback_create","military.area_defense_create","localization.resolve","diplomacy.call_ally","focus.describe","world.observe","military.leader_recruit","map.observe","research.assign_scientist","military.army_create_all","military.army_split_half","military.leader_promote","military.army_group_create","military.army_group_assign","military.army_group_leader_assign","military.template_update","politics.select_idea","politics.replace_idea","officer_corps.unlock_grand_doctrine","officer_corps.unlock_sub_doctrine","production.set_mio","research.close_screen","events.dismiss_popup","peace.select_take_state","peace.submit","peace.done","supply.set_motorization","military.order_options","time.pause", "time.wait", "time.advance", "research.observe", "research.start", "research.replace", "construction.observe", "construction.queue", "production.observe", "production.assign", "production.create", "focus.observe", "focus.select", "military.observe", "military.redeploy", "inventory.observe", "campaign.save", "campaign.load", "military.move", "military.attack", "military.cancel", "politics.observe", "politics.select_law", "campaign.observe", "events.observe", "events.choose", "politics.appoint_advisor", "trade.import", "trade.modify", "trade.cancel", "military.train", "military.deploy", "military.offensive_delete","military.offensive_options","military.offensive_create","military.offensive_create_selected","military.plan_enable","military.plan_disable","military.frontline_options", "military.frontline_create", "military.frontline_delete", "military.army_leader_options", "military.army_leader_assign", "military.army_training", "military.plan_assign", "military.army_assign", "military.army_create", "military.exercise", "diplomacy.improve_relations", "diplomacy.stop_improving", "diplomacy.request_military_access", "diplomacy.send_attache", "diplomacy.request_market_access", "diplomacy.request_lend_lease", "market.observe", "market.purchase", "equipment.designer_observe", "equipment.create_variant", "air.training", "air.assign_region", "air.mission_enable", "air.mission_disable", "air.region_options", "navy.fleet_region_options", "navy.add_fleet_region", "navy.set_mission", "navy.return_home", "decisions.describe", "decisions.select", "diplomacy.justification_options", "diplomacy.justify_state","diplomacy.cancel_justification","diplomacy.declaration_options","diplomacy.declare_war"))
    parser.add_argument("--template",type=int)
    parser.add_argument("--province",type=int)
    parser.add_argument("--contract",type=int)
    parser.add_argument("--quote",type=int)
    parser.add_argument("--units",type=int)
    parser.add_argument("--advisor",type=int)
    parser.add_argument("--event",type=int)
    parser.add_argument("--option",type=int)
    parser.add_argument("--goal-index",type=int)
    parser.add_argument("--selected-units-json",type=Path)
    parser.add_argument("--plan",type=int)
    parser.add_argument("--unit")
    parser.add_argument("--target",type=int)
    parser.add_argument("--hours", type=int, default=0)
    parser.add_argument("--technology", type=int, default=0)
    parser.add_argument("--slot",type=int)
    parser.add_argument("--focus",type=int)
    parser.add_argument("--equipment",type=int)
    parser.add_argument("--line",type=int)
    parser.add_argument("--factories",type=int)
    parser.add_argument("--location",type=int)
    parser.add_argument("--building",type=int)
    args = parser.parse_args()
    try:
        selected=json.loads(args.selected_units_json.read_text(encoding="utf-8"))if args.selected_units_json else None
        if args.operation=="production.create" and args.equipment is None:raise ValueError("PRODUCTION_CREATE_EQUIPMENT_REQUIRED")
        if args.operation=="research.replace" and args.slot is None:raise ValueError("RESEARCH_REPLACE_SLOT_REQUIRED")
        if args.operation=="military.offensive_create_selected" and selected is None:raise ValueError("OFFENSIVE_SELECTED_UNITS_REQUIRED")
        if args.operation=="military.plan_assign" and args.plan is None:raise ValueError("PLAN_ASSIGN_PLAN_ID_REQUIRED")
        if args.operation=="diplomacy.declare_war" and args.goal_index is None:raise ValueError("DECLARATION_GOAL_INDEX_REQUIRED")
        if args.operation=="peace.select_take_state" and (args.target is None or args.province is None):raise ValueError("PEACE_TARGET_AND_STATE_REQUIRED")
        if args.operation in ("diplomacy.justification_options","diplomacy.justify_state") and args.target is None:raise ValueError("WAR_JUSTIFICATION_TARGET_REQUIRED")
        if args.operation=="diplomacy.justify_state" and args.province is None:raise ValueError("WAR_JUSTIFICATION_STATE_REQUIRED")
        result = act(args.host,args.pid,args.operation,args.target if args.operation in ("peace.select_take_state","diplomacy.improve_relations","diplomacy.stop_improving", "diplomacy.request_military_access","diplomacy.send_attache","diplomacy.request_market_access","diplomacy.request_lend_lease","diplomacy.cancel_justification","diplomacy.declaration_options","diplomacy.declare_war","diplomacy.justification_options","diplomacy.justify_state") and args.target is not None else args.template if args.template is not None else args.contract if args.contract is not None else args.quote if args.quote is not None else args.advisor if args.advisor is not None else args.event if args.event is not None else args.focus if args.focus is not None else args.equipment if args.equipment is not None else args.line if args.line is not None else args.location if args.location is not None else args.slot if args.slot is not None else args.hours,unit=args.unit,selected_units=selected,technology=args.goal_index if args.operation=="diplomacy.declare_war" and args.goal_index is not None else args.plan if args.operation=="military.plan_assign" and args.plan is not None else 0 if args.operation in ("diplomacy.improve_relations","diplomacy.stop_improving", "diplomacy.request_military_access","diplomacy.cancel_justification","diplomacy.declaration_options","diplomacy.justification_options") else args.province if args.province is not None else args.units if args.units is not None else args.option if args.option is not None else args.target if args.target is not None else args.factories if args.factories is not None else args.building if args.building is not None else args.technology)
    except (OSError,ValueError,TimeoutError) as error:
        result=dict(status="client_error",code=str(error))
    print(json.dumps(result,sort_keys=True))
    raise SystemExit(0 if result.get("status")=="completed" and result.get("code")=="OK" else 1)
