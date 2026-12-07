"""Real paused-game controller guard tests; no strategic policy or visual input."""
import argparse,json,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/"tools"));from observe import observe
p=argparse.ArgumentParser();p.add_argument("--host",type=Path,required=True);p.add_argument("--pid",type=int,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();r=a.output.resolve()
if r.exists():raise SystemExit("FRESH_REPORT_REQUIRED")
r.mkdir(parents=True);before=observe(a.pid);rows=[]
for name,input_text in [("eof",""),("duplicate_key",'{"turn":1,"turn":2}\n'),("timeout",None),("surrogate",r'{"turn":1,"reason":"\ud800"}'+"\n")]:
 command=[sys.executable,str(ROOT/"tools/player_session.py"),"--host",str(a.host),"--pid",str(a.pid),"--output",str(r/name),"--emit","reference","--decision-timeout","1"]
 if input_text is None:
  proc=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE);proc.wait(timeout=30);stdout=proc.stdout.read();stderr=proc.stderr.read();proc.stdin.close();code=proc.returncode
 else:
  result=subprocess.run(command,input=input_text.encode("utf-8"),capture_output=True,timeout=30);stdout,stderr,code=result.stdout,result.stderr,result.returncode
 manifest=json.loads((r/name/"session.json").read_text(encoding="utf-8"));row=dict(name=name,command=command,exit=code,stdout=stdout.decode("utf-8","replace"),stderr=stderr.decode("utf-8","replace"),session=manifest);rows.append(row)
 (r/"result.json").write_text(json.dumps(dict(accepted=False,before=before,rows=rows),indent=2),encoding="utf-8")
 expected={"surrogate":"ERROR:","eof":"MODEL_EOF","duplicate_key":"ERROR:DUPLICATE_JSON_KEY","timeout":"DECISION_TIMEOUT"}[name]
 assert (manifest["stop_reason"].startswith(expected) if name=="surrogate" else manifest["stop_reason"]==expected) and manifest["actions"]==0 and manifest["paused_confirmed"]
 assert code==(1 if name in ("duplicate_key","surrogate") else 0),row
 print(name,code,expected,flush=True)
after=observe(a.pid);assert before["state"]==after["state"] and after["time"]["paused"]
(r/"result.json").write_text(json.dumps(dict(accepted=True,before=before,after=after,rows=rows),indent=2),encoding="utf-8");print("REAL_GUARDS_PRESERVED_PAUSED_GAME")
