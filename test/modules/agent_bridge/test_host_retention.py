import ast,unittest
from pathlib import Path
source=Path(__file__).with_name('run_time_host.py');tree=ast.parse(source.read_text());fn=next(x for x in tree.body if isinstance(x,ast.FunctionDef)and x.name=='retain_sample');env={};exec(compile(ast.Module(body=[fn],type_ignores=[]),str(source),'exec'),env);retain=env['retain_sample']
class Tests(unittest.TestCase):
 def test_large_sequence_is_bounded(self):
  ledger={'samples':[]}
  for n in range(10000):retain(ledger,{'revision':n})
  self.assertEqual(len(ledger['samples']),256);self.assertEqual(ledger['sample_count'],10000);self.assertEqual(ledger['dropped_samples'],9744);self.assertEqual(ledger['samples'][0]['revision'],9744);self.assertEqual(ledger['samples'][-1]['revision'],9999)
 def test_configured_limit(self):
  ledger={'samples':[]}
  for n in range(20):retain(ledger,n,8)
  self.assertEqual(ledger['samples'],list(range(12,20)));self.assertEqual(ledger['dropped_samples'],12)
 def test_invalid_limit_before_mutation(self):
  ledger={'samples':[]}
  with self.assertRaises(ValueError):retain(ledger,{},0)
  self.assertEqual(ledger,{'samples':[]})
if __name__=='__main__':unittest.main()
