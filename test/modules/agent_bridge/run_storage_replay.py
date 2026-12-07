import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();source=a.source_root.resolve();out=a.output.resolve()
if out.exists()or not out.is_relative_to(ROOT/'test/reports'):raise SystemExit('FRESH_PRIVATE_OUTPUT_REQUIRED')
out.mkdir(parents=True);text=(ROOT/'test/modules/agent_bridge/storage_fixture.c').read_text(encoding='ascii').replace('"../../../src/','"'+(source/'src').as_posix()+'/')
if (source/'src/plugin/agent_bridge/campaign_storage.inc').exists():text='#define STORAGE_SOURCE_AVAILABLE\n'+text
(out/'fixture.c').write_text(text,encoding='ascii')
def run(cmd):
 x=subprocess.run(cmd,cwd=out,capture_output=True,timeout=180);return dict(command=cmd,exit=x.returncode,stdout=x.stdout.decode('utf-8','replace'),stderr=x.stderr.decode('utf-8','replace'))
vc='C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat';build=run('cmd /d /s /c "'+f'"{vc}" >nul && cl /nologo /TC /O2 fixture.c /Fe:fixture.exe /Fo:fixture.obj'+'"');result=run([str(out/'fixture.exe')])if not build['exit']else build
ledger=dict(build=build,result=result,scope='Actual storage C helpers and Windows filesystem; native game save is a synthetic writer, not a real game test')
if result['exit']==0:
 for n in ['empty','nine','preview']:ledger[n]=json.loads((out/('catalog-'+n+'.json')).read_text())
 assert ledger['empty']['next_free_slot']==1 and ledger['nine']['next_free_slot']==10
 assert ledger['preview']['next_free_slot']==15 and ledger['preview']['entries_truncated']and len(ledger['preview']['entries'])==256
 assert ledger['preview']['occupied_count']==315 and ledger['preview']['file_entry_count']==316
(out/'result.json').write_text(json.dumps(ledger,indent=2),encoding='utf-8');print(json.dumps(result));raise SystemExit(result['exit'])
