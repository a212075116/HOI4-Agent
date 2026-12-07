import copy,sys
from pathlib import Path
source=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1];sys.path.insert(0,str(source/'tools'))
from episode import validate_decision
snap={'session':{'id':'fixture','pid':7},'world':{'incarnation':2},'action_revision':11,'state':{'player_country':{'id':1}}}
p={'available':True,'pending':True,'complete':True,'capability_catalog_version':1,'supported_actions':['peace.select_take_state','peace.submit','peace.done'],'can_act':True,'can_submit':False,'can_done':True,'round':0,'score_available':160,'selected_count':0,'context':{k:copy.deepcopy(snap[k]) for k in ('session','world','action_revision')},'options':[{'type':'take_state','target_country':6,'state_id':8,'price':45,'selectable':True,'already_selected':False}]}
state={'snapshot':snap,'politics':{'peace':p}}
def decision(op,param=0,secondary=0):return {'operation':op,'parameter':param,'secondary':secondary,'world':2,'action_revision':11,'reason':'fixture'}
cases=[]
def check(name,s,d,accept):
 try: validate_decision(s,d);got=True
 except (ValueError,KeyError,TypeError):got=False
 ok=got==accept;cases.append(ok);print(('PASS ' if ok else 'FAIL ')+name)
check('valid_select',copy.deepcopy(state),decision('peace.select_take_state',6,8),True)
check('valid_done',copy.deepcopy(state),decision('peace.done'),True)
s=copy.deepcopy(state);s['politics']['peace'].update(selected_count=1,can_submit=True,can_done=False);check('valid_submit',s,decision('peace.submit'),True)
for name,mut in [('missing_catalog',lambda s:s['politics'].pop('peace')),('unavailable',lambda s:s['politics']['peace'].__setitem__('available',False)),('not_pending',lambda s:s['politics']['peace'].__setitem__('pending',False)),('incomplete',lambda s:s['politics']['peace'].__setitem__('complete',False)),('stale_world',lambda s:s['politics']['peace']['context']['world'].__setitem__('incarnation',3)),('stale_revision',lambda s:s['politics']['peace']['context'].__setitem__('action_revision',10)),('stale_session',lambda s:s['politics']['peace']['context']['session'].__setitem__('id','other')),('inactive',lambda s:s['politics']['peace'].__setitem__('can_act',False)),('illegal',lambda s:s['politics']['peace']['options'][0].__setitem__('selectable',False)),('already_selected',lambda s:s['politics']['peace']['options'][0].__setitem__('already_selected',True)),('too_expensive',lambda s:s['politics']['peace']['options'][0].__setitem__('price',161)),('negative_round',lambda s:s['politics']['peace'].__setitem__('round',-1)),('wrong_country',lambda s:s['politics']['peace']['options'][0].__setitem__('target_country',7)),('wrong_state',lambda s:s['politics']['peace']['options'][0].__setitem__('state_id',9))]:
 s=copy.deepcopy(state);mut(s);check(name,s,decision('peace.select_take_state',6,8),False)
s=copy.deepcopy(state);s['politics']['peace'].__setitem__('round',1);check('later_round_allowed',s,decision('peace.select_take_state',6,8),True)
s=copy.deepcopy(state);check('no_empty_submit',s,decision('peace.submit'),False)
s=copy.deepcopy(state);s['politics']['peace'].update(selected_count=1,can_submit=True,can_done=False);check('no_done_with_staged',s,decision('peace.done'),False)
print('PEACE_MODEL_CONTRACT '+('PASS' if all(cases) else 'FAIL')+' cases='+str(len(cases)))
raise SystemExit(0 if all(cases) else 1)
