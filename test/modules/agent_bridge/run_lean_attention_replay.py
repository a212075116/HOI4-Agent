"""Source-selected Python checkpoint fixture; not live timing evidence."""
import argparse,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=a.output.resolve()
if out.exists() or not out.is_relative_to(ROOT/'test/reports'):raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
out.mkdir(parents=True)
if not (a.source_root/'tools/attention_wait.py').exists():
 result=dict(command=['source-capability-check',str(a.source_root)],exit=1,stdout='LEAN_ATTENTION_UNAVAILABLE\r\n',stderr='')
else:
 cmd=[sys.executable,str(ROOT/'test/modules/agent_bridge/test_lean_attention.py'),'--source-root',str(a.source_root)]
 p=subprocess.run(cmd,cwd=ROOT,capture_output=True);result=dict(command=cmd,exit=p.returncode,stdout=p.stdout.decode('utf-8','replace'),stderr=p.stderr.decode('utf-8','replace'))
(out/'result.json').write_text(json.dumps({'result':result},indent=2),encoding='utf-8');print(json.dumps(result));raise SystemExit(result['exit'])
