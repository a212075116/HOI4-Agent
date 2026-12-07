"""Model frontier/redeployment contract; synthetic data, no game writes."""
import copy,sys
from pathlib import Path
source=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1]
sys.path.insert(0,str(source/'tools'))
from episode import validate_decision
unit='0000000200000033';snap={'session':{'id':'fixture'},'world':{'incarnation':2},'action_revision':19,'state':{'player_country':{'id':1}}}
state={'snapshot':snap,'military':{'units':[{'id':unit,'province':100,'destination':0}],'movement_options':[]},'declaration_options':{'available':True,'target_country_id':6,'context':{k:snap[k] for k in ('session','world','action_revision')},'frontier':{'available':True,'complete':True,'enemy_units_read':False,'target_country_id':6,'borders':[{'own_province':200,'target_province':300}],'redeploy_options':[{'unit':unit,'from':100,'to':200,'legal_redeploy':True}]}}}
decision={'operation':'military.redeploy','parameter':0,'secondary':200,'unit':unit,'world':2,'action_revision':19,'reason':'Position an owned unit at an observed frontier'}
def run(name,s,d,expected):
 try:validate_decision(s,d);allowed=True
 except ValueError:allowed=False
 ok=allowed==expected;print(('PASS ' if ok else 'FAIL ')+name);return ok
ok=[];ok.append(run('valid_quote',state,decision,True))
x=copy.deepcopy(state);x.pop('declaration_options');ok.append(run('missing_quote',x,decision,False))
x=copy.deepcopy(state);x['declaration_options']['context']['action_revision']+=1;ok.append(run('stale_quote',x,decision,False))
x=copy.deepcopy(state);x['declaration_options']['frontier']['complete']=False;ok.append(run('incomplete_frontier',x,decision,False))
x=copy.deepcopy(state);x['declaration_options']['frontier']['enemy_units_read']=True;ok.append(run('hidden_enemy_data',x,decision,False))
x=copy.deepcopy(state);x['declaration_options']['frontier']['redeploy_options'][0]['legal_redeploy']=False;ok.append(run('native_illegal',x,decision,False))
x=copy.deepcopy(state);x['military']['units'][0]['destination']=101;ok.append(run('unit_moving',x,decision,False))
x=copy.deepcopy(decision);x['unit']='0000000300000033';ok.append(run('unknown_unit',state,x,False))
x=copy.deepcopy(decision);x['secondary']=201;ok.append(run('unquoted_destination',state,x,False))
x=copy.deepcopy(state);x.pop('declaration_options');x['military']['movement_options']=[{'from':100,'target':200,'edge_kind':0,'owner':1,'controller':1}];ok.append(run('legacy_adjacent',x,decision,True))
x=copy.deepcopy(state);x.pop('declaration_options');x['military']['units'].append({'id':'0000000300000033','province':200,'destination':0});ok.append(run('legacy_occupied',x,decision,True))
x=copy.deepcopy(state);x['declaration_options']['context']['session']={'id':'other'};ok.append(run('stale_session',x,decision,False))
x=copy.deepcopy(state);x['declaration_options']['frontier']['target_country_id']=20;ok.append(run('wrong_target_context',x,decision,False))
x=copy.deepcopy(state);x['declaration_options']['frontier']['borders']=[];ok.append(run('missing_border',x,decision,False))
x=copy.deepcopy(state);x['declaration_options']['frontier']['redeploy_options'][0]['unit']='0000000300000033';ok.append(run('wrong_quoted_unit',x,decision,False))
legacy={'operation':'military.redeploy','parameter':2,'secondary':200,'world':2,'action_revision':19,'reason':'Legacy request remains server-validated'};ok.append(run('legacy_v1_shape_unchanged',state,legacy,True))
print('FRONTIER_MODEL_CONTRACT '+('PASS' if all(ok) else 'FAIL')+' cases='+str(len(ok)))
raise SystemExit(0 if all(ok) else 1)
