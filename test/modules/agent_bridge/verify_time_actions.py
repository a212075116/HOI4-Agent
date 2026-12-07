import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from act import act, exchange, REQUEST, ticks
from observe import observe
from read_live_reference import inspect

parser = argparse.ArgumentParser(description="Verify typed time actions in an already owned private game, never visual input")
parser.add_argument("--host", type=Path, required=True)
parser.add_argument("--pid", type=int, required=True)
parser.add_argument("--report", type=Path, required=True)
parser.add_argument("--load-cancel", action="store_true", help="Explicit private lifecycle diagnostic, not an Agent action")
args = parser.parse_args()
host, report = args.host.resolve(), args.report.resolve()
if not report.is_relative_to(ROOT / "test/reports") or report.exists():
    raise SystemExit("FRESH_PRIVATE_REPORT_REQUIRED")
report.mkdir(parents=True)
ledger = dict(pid=args.pid, host=str(host), actions=[], rejections=[], errors=[])

def flush():
    (report / "result.json").write_text(json.dumps(ledger, indent=2), encoding="utf-8")

def packet(snapshot):
    return [0x31414348, 1, 64, 1, time.time_ns(), int(snapshot["session"]["id"].split("-")[1], 16), snapshot["world"]["incarnation"], snapshot["action_revision"], ticks()+10000, 0, 0]

def reject(name, index, value, expected):
    before = observe(args.pid)
    fields = packet(before)
    fields[index] = value
    receipt = exchange(host, args.pid, REQUEST.pack(*fields))
    after = observe(args.pid)
    row = dict(name=name, request=fields, receipt=receipt, before=before, after=after)
    ledger["rejections"].append(row)
    assert receipt["status"] == "rejected" and receipt["code"] == expected, row
    assert before["state"]["date"]["raw"] == after["state"]["date"]["raw"] and after["time"]["paused"], row
    print(name, receipt["code"], flush=True)

try:
    initial = observe(args.pid)
    ledger["initial"] = initial
    ledger["reference_before"] = inspect(args.pid, host)
    for operation, hours in (("time.pause", 0), ("time.advance", 1), ("time.advance", 2)):
        before = observe(args.pid)
        receipt = act(host, args.pid, operation, hours)
        after = observe(args.pid)
        ledger["actions"].append(dict(operation=operation, hours=hours, before=before, receipt=receipt, after=after))
        assert receipt["status"] == "completed" and receipt["code"] == "OK" and receipt["paused"], receipt
        assert after["state"]["date"]["raw"]-before["state"]["date"]["raw"] == hours, receipt
        assert after["time"]["paused"] and after["world"] == before["world"]
        print(operation, hours, receipt["code"], receipt["before_raw"], receipt["after_raw"], flush=True)
    stable = observe(args.pid)
    time.sleep(2.5)
    ledger["paused_after_wait"] = observe(args.pid)
    assert ledger["paused_after_wait"]["state"]["date"]["raw"] == stable["state"]["date"]["raw"]
    assert ledger["paused_after_wait"]["action_revision"] == stable["action_revision"]
    for row in (("bad-operation",3,999,"BAD_REQUEST"), ("wrong-publisher",5,1,"SESSION_MISMATCH"), ("wrong-world",6,999,"WORLD_MISMATCH"), ("stale-revision",7,1,"REVISION_MISMATCH"), ("expired",8,1,"EXPIRED")):
        reject(*row)
    fields = packet(observe(args.pid))
    first = exchange(host, args.pid, REQUEST.pack(*fields))
    file = Path(first["receipt_path"])
    file.rename(file.with_suffix(".original"))
    duplicate = exchange(host, args.pid, REQUEST.pack(*fields))
    assert duplicate["code"] == "DUPLICATE"
    ledger["duplicate"] = dict(first=first, second=duplicate)
    current=observe(args.pid)
    fields=packet(current);fields[3]=2;fields[9]=24;fields[8]=ticks()+500
    timeout_receipt=exchange(host,args.pid,REQUEST.pack(*fields))
    ledger["timeout_repaused"]=timeout_receipt
    assert timeout_receipt["code"]=="TIMEOUT" and timeout_receipt["paused"], timeout_receipt
    print("timeout",timeout_receipt["code"],"paused",timeout_receipt["paused"],flush=True)
    ledger["reference_after"] = inspect(args.pid, host)
    ledger["observed_natural_hours"] = 3
    if args.load_cancel:
        before = observe(args.pid)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(act, host, args.pid, "time.advance", 24)
            for _ in range(200):
                state = observe(args.pid)
                if state["time"] and not state["time"]["paused"]:
                    break
                if future.done():
                    raise RuntimeError("ADVANCE_ENDED_BEFORE_LOAD:" + str(future.result()))
                time.sleep(.02)
            else:
                raise RuntimeError("ADVANCE_NOT_STARTED")
            request = host / "reports" / ("lifecycle-" + str(args.pid) + ".request")
            temp = request.with_suffix(".tmp")
            temp.write_text("1", encoding="ascii")
            os.replace(temp, request)
            receipt = future.result(timeout=60)
            ledger["load_cancel"] = dict(before=before, receipt=receipt, transitions=[])
            assert receipt["status"] == "cancelled" and receipt["code"] == "WORLD_MISMATCH", receipt
        for _ in range(1500):
            try:
                state = observe(args.pid)
                if state["world"] and state["world"]["incarnation"] > before["world"]["incarnation"]:
                    break
            except (ValueError,OSError):
                pass
            time.sleep(.02)
        else:
            raise RuntimeError("NEW_NATIVE_WORLD_NOT_OBSERVED")
        ledger["load_cancel"]["after"] = state
        assert state["session"] == before["session"]
        fields = packet(state)
        fields[6] = before["world"]["incarnation"]
        old = exchange(host, args.pid, REQUEST.pack(*fields))
        ledger["load_cancel"]["old_world_rejected"] = old
        assert old["code"] == "WORLD_MISMATCH"
        if not state["capabilities"]["time_control"]["available"]:
            current = observe(args.pid)
            attempts=[]
            for attempt in range(4):
                current=observe(args.pid)
                fields=packet(current)
                context=exchange(host,args.pid,REQUEST.pack(*fields))
                attempts.append(dict(request=fields,receipt=context))
                if context["code"]!="REVISION_MISMATCH":break
            ledger["load_cancel"]["native_block_respected"] = attempts
            assert context["code"] == "CONTEXT_UNAVAILABLE", attempts
        print("load_cancel", receipt["code"], "world", before["world"], "->", state["world"], flush=True)
except (Exception, KeyboardInterrupt) as error:
    ledger["errors"].append(type(error).__name__ + ": " + str(error))
finally:
    ledger["accepted"] = not ledger["errors"]
    flush()
    print(json.dumps(dict(accepted=ledger["accepted"], errors=ledger["errors"])), flush=True)
raise SystemExit(0 if ledger["accepted"] else 1)
