MAX_SLOT=99_999_999
LEGACY_MAX=8

def slot_max(snapshot):
    return MAX_SLOT if snapshot.get("capabilities",{}).get("campaign",{}).get("catalog_available") else LEGACY_MAX

def valid_slot(slot,snapshot):
    return type(slot)is int and 1<=slot<=slot_max(snapshot)
