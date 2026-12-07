"""Current-variant capability projection and conservative production-create checks."""
import re


def _production_context(state):
    if not isinstance(state,dict):return None,None,None,None
    snap=state.get("snapshot");prod=state.get("production")
    if not isinstance(snap,dict) or not isinstance(prod,dict):return None,None,None,None
    caps=snap.get("capabilities");clock=snap.get("time")
    if not isinstance(caps,dict) or not isinstance(clock,dict):return None,None,None,None
    cap=caps.get("production")
    if not isinstance(cap,dict):return None,None,None,None
    return snap,prod,caps,cap


def integrate_production_capability(state):
    snap,prod,caps,cap=_production_context(state)
    if snap is None:return
    version=prod.get("create_capability_version")
    ready=(type(version) is int and version==1 and prod.get("equipment_choices_available") is True and
           cap.get("available") is True and cap.get("assign_available") is True and snap.get("mode")=="singleplayer" and
           snap["time"].get("paused") is True)
    if ready:
        cap["create_available"]=True
        actions=caps.get("actions");allowed=actions.get("allowed") if isinstance(actions,dict) else None
        if isinstance(allowed,list) and "production.create" not in allowed:allowed.append("production.create")


def validate_production_create(state,index,secondary):
    if type(index) is not int or not 0<=index<4096 or type(secondary) is not int or secondary!=0:raise ValueError("PRODUCTION_CREATE_PARAMETERS_INVALID")
    snap,prod,caps,cap=_production_context(state)
    if snap is None:raise ValueError("PRODUCTION_CREATE_CAPABILITY_UNAVAILABLE")
    version=prod.get("create_capability_version")
    if (snap.get("mode")!="singleplayer" or snap["time"].get("paused") is not True or cap.get("create_available") is not True or
        type(version) is not int or version!=1 or prod.get("equipment_choices_available") is not True):raise ValueError("PRODUCTION_CREATE_CAPABILITY_UNAVAILABLE")
    rows=prod.get("equipment_choices")
    if not isinstance(rows,list):raise ValueError("PRODUCTION_CREATE_CHOICES_INVALID")
    matches=[row for row in rows if isinstance(row,dict) and type(row.get("equipment")) is int and row["equipment"]==index]
    if len(matches)!=1:raise ValueError("PRODUCTION_CREATE_CURRENT_CHOICE_REQUIRED")
    row=matches[0];ident=row.get("equipment_id")
    if (not isinstance(ident,str) or not re.fullmatch("[0-9a-f]{16}",ident) or int(ident,16)==0 or
        row.get("military_line_supported") is not True or row.get("already_producing") is not False):raise ValueError("PRODUCTION_CREATE_INELIGIBLE")
