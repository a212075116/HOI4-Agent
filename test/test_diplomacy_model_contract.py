"""Model contract checks using a captured structured diplomacy snapshot; no game writes."""
import copy,json,sys
from pathlib import Path
source=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1]
fixture=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None
sys.path.insert(0,str(source/'tools'))
from episode import validate_decision
if fixture:s=json.loads(fixture.read_text(encoding='utf-8'))
else:s={'snapshot':{'session':{'id':'fixture'},'world':{'incarnation':2},'action_revision':19},'politics':{'diplomacy':{'available':True,'catalog_complete':True,'capability_catalog_version':1,'targets':[{'country_id':6}],'supported_actions':['diplomacy.justification_options','diplomacy.justify_state','diplomacy.declaration_options','diplomacy.declare_war'],'declaration':{'available':True}}}}
if 'diplomacy' in s:s={'snapshot':s['snapshot'],'politics':{'diplomacy':s['diplomacy']}}
snap=s['snapshot'];base={'world':snap['world']['incarnation'],'action_revision':snap['action_revision'],'reason':'Validate current public target','parameter':6,'secondary':0}

def expect_allowed(name,state,decision):
 try: validate_decision(state,decision)
 except ValueError as e:print('FAIL '+name+' '+str(e));return False
 print('PASS '+name);return True
def expect_rejected(name,state,decision):
 try: validate_decision(state,decision)
 except ValueError:print('PASS '+name);return True
 print('FAIL '+name+' unexpectedly allowed');return False

ok=[];ask=dict(base,operation='diplomacy.justification_options');ok.append(expect_allowed('current_war_catalog',s,ask))
invalid=copy.deepcopy(s);invalid['politics']['diplomacy']['catalog_complete']=False;ok.append(expect_rejected('incomplete_catalog',invalid,ask))
invalid=copy.deepcopy(ask);invalid['parameter']=32767;ok.append(expect_rejected('unknown_target',s,invalid))
invalid=copy.deepcopy(ask);invalid['action_revision']+=1;ok.append(expect_rejected('stale_revision',s,invalid))
request=dict(base,operation='diplomacy.declaration_options');ok.append(expect_allowed('declaration_options',s,request))
noquote=dict(base,operation='diplomacy.declare_war',secondary=1);ok.append(expect_rejected('declare_without_quote',s,noquote))
quoted=copy.deepcopy(s);quoted['declaration_options']={'available':True,'complete':True,'target_country_id':6,'at_war':False,'context':{k:snap[k] for k in ('session','world','action_revision')},'options':[{'index':1,'can_declare':True}]}
ok.append(expect_allowed('current_eligible_quote',quoted,noquote))
for name,change in [('quote_stale_revision',lambda q:q['context'].__setitem__('action_revision',q['context']['action_revision']+1)),('quote_wrong_target',lambda q:q.__setitem__('target_country_id',20)),('quote_at_war',lambda q:q.__setitem__('at_war',True)),('quote_ineligible',lambda q:q['options'][0].__setitem__('can_declare',False))]:
 invalid=copy.deepcopy(quoted);change(invalid['declaration_options']);ok.append(expect_rejected(name,invalid,noquote))
print('MODEL_WAR_CATALOG '+('PASS' if all(ok) else 'FAIL')+' cases='+str(len(ok)))
raise SystemExit(0 if all(ok) else 1)
