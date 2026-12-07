"""Exercise actual host cleanup finally body with a private fake process, never a game."""
import argparse,ast,json,tempfile,time,types,unittest
from pathlib import Path
p=argparse.ArgumentParser(add_help=False);p.add_argument('--source',type=Path,default=Path(__file__).with_name('run_time_host.py'));a,rest=p.parse_known_args()
if not a.source.is_file():print('HOST_SOURCE_UNAVAILABLE fixture_only=1');raise SystemExit(1)
source=ast.parse(a.source.read_text(encoding='utf-8-sig'));node=next(n for n in source.body if isinstance(n,ast.Try));body=ast.Module(body=node.finalbody,type_ignores=[])
functions=[n for n in source.body if isinstance(n,ast.FunctionDef) and n.name=='shutdown_requested']
class Tests(unittest.TestCase):
 def run_case(self,seconds,elapsed,stop,should_close):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);(root/'hoi4mcpagent_function_log.log').write_text('fixture');calls=[];flushed=[]
   if stop:(root/'stop.request').touch()
   state={'exit':None}
   def close(process,timeout):calls.append(timeout);state['exit']=0;return True
   env={'a':types.SimpleNamespace(owner_seconds=seconds),'started':time.monotonic()-elapsed,'time':time,'report':root,'host':root,'process':types.SimpleNamespace(pid=1,poll=lambda:state['exit']),'ledger':{'pid':1,'errors':[],'monitor_exception':{'type':'KeyboardInterrupt','message':''}},'close':close,'observe':lambda pid:(_ for _ in ()).throw(ValueError('PROCESS_UNAVAILABLE')),'flush':lambda:flushed.append(True),'json':json,'print':lambda *args,**kw:None}
   exec(compile(ast.Module(body=functions,type_ignores=[]),str(a.source),'exec'),env)
   exec(compile(body,str(a.source),'exec'),env)
   self.assertEqual(bool(calls),should_close);self.assertEqual(state['exit'],0 if should_close else None);self.assertTrue(flushed)
 def test_unlimited_monitor_interrupt_leaves_game(self):self.run_case(0,600,False,False)
 def test_unlimited_long_lifetime_leaves_game(self):self.run_case(0,90000,False,False)
 def test_bounded_early_monitor_fault_leaves_game(self):self.run_case(1200,100,False,False)
 def test_explicit_stop_closes(self):self.run_case(0,100,True,True)
 def test_bounded_deadline_closes(self):self.run_case(1200,1201,False,True)
if __name__=='__main__':unittest.main(argv=[__file__]+rest)
