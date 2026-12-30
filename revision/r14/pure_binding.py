"""Tool interface and offline replay of no-elaboration queries. No new model predictions."""
import sys,json,contextlib,math,re
from collections import Counter
from archive import ROOT,FINAL,OUT,read,write,CASES
from rank_replay import IntelligentRetriever
from budget_replay import EXPERTS,generate,ArchiveClient,RequestCaptured,netlist_engine,MODEL_CONTRACT
from revision_preparation import normalize_plan
from spice_contract import component_bindings
OLD=ROOT/'experiments'
sys.path.insert(0,str(OLD/'reproducibility'))
from tcad_supplement.legacy import _normalize_circuit_type
FORMAL=read(OLD/'routing-fix-v1-work/formal_manifest.json')


class Selection:
    def __init__(self,requirement,lookup):
        self.lookup=lookup
        self.options={}
        self.messages=[dict(role='system',content='Select physical parts for the requirement. Reply in JSON. Query the library with {"queries":["name", ...]}. You can query again. Bind only returned options with {"components":[{"uid":"PART1","option":"Q1","lib_id":"actual returned ID","quantity":1}]}. Repeat an option for multiple parts as needed.'),dict(role='user',content=requirement)]

    def search(self,queries):
        if not isinstance(queries,list) or not queries or not all(isinstance(q,str) and q.strip() for q in queries):raise ValueError('missing query')
        answers=[]
        for query in queries:
            key='Q'+str(len(self.options)+1);hit=self.lookup(query)
            data=hit.get('data') if hit and hit.get('status')=='success' else None
            if data and (not data.get('raw_symbol_definition') or not data.get('lib_id')):data=None
            self.options[key]=(query,data)
            answers.append(dict(query=query,option=key,component={k:data.get(k) for k in ('lib_id','pins','description','source_library')} if data else None))
        self.messages.extend([dict(role='assistant',content=json.dumps(dict(queries=queries))),dict(role='user',content=json.dumps(answers))])
        return answers

    def bind(self,items):
        parts=[]
        for item in items:
            key=item['option'];query,data=self.options.get(key,(None,None))
            if not data or data['lib_id']!=item.get('lib_id'):raise ValueError('unknown or inconsistent library selection')
            if not re.fullmatch('[A-Za-z][A-Za-z0-9_]*',item.get('uid','')):raise ValueError('invalid uid')
            parts.append(dict(uid=item['uid'],search_query=query,option=key,quantity=item.get('quantity',1)))
        plan=normalize_plan(dict(components=parts))
        records={x['uid']:dict(self.options[x['option']][1],uid=x['uid'],planned_value='') for x in plan['components']}
        if len({k.upper() for k in records})!=len(records):raise ValueError('duplicate UID')
        bindings=component_bindings(plan['components'],records)
        assert all(records[b['physical_uid']]['lib_id']==b['library_id'] for b in bindings)
        return plan,records,bindings


def downstream(case,plan,records,bindings,folder):
    req=case['user_requirement'];route=_normalize_circuit_type(req,'amplifier')
    target=case['targets'];metric=target['metric'];v=target['value']
    gain='max_gain_db' if 'common-emitter' in req.lower() else 'midband_gain_db'
    key,val=((gain,20*math.log10(abs(v))) if 'gain' in metric else ('cutoff_freq_hz',v) if 'cutoff' in metric else ('led_current_ma',v*1000) if 'current' in metric else ('v_out_avg_v',v))
    expert=EXPERTS[route]();expert.set_targets(dict(metric=key,value=val))
    plan.update(circuit_type=route,model_contract=MODEL_CONTRACT,elaborated_requirement=req+'\nShared public interface:\n'+case['interface']+'\nPublic topology acceptance scope:\n'+FORMAL['public_topology_scope'][case['topology']])
    (folder/'retrieved.json').write_text(json.dumps(records))
    engine=netlist_engine.NetlistEngine.__new__(netlist_engine.NetlistEngine)
    engine.client=ArchiveClient();engine.client.response=None
    try:generate(engine,expert,plan,folder,'full',FORMAL['seed_base']+int(case['id'][-3:])*10+1,[])
    except RequestCaptured:pass
    else:raise RuntimeError('expected an intercepted synthesis request')
    assert engine.last_component_bindings==bindings
    content=engine.client.request['messages'][-1]['content']
    assert req in content and json.loads(content.split('Physical-to-SPICE bindings:\n')[-1])==bindings
    (folder/'synthesis_messages.json').write_text(json.dumps(engine.client.request['messages'],indent=2))
    return route


def replay():
    base=FINAL.parent/'component_studies/component_planning_50'
    req={x['id']:x['user_requirement'] for x in read(base/'statistics/tasks.json')}
    files=list((base/'raw_batches').glob('*/results/*/*/no_elaboration/record.json'))+list((FINAL/'component_records').glob('*/*/*/no_elaboration/record.json'))
    client=IntelligentRetriever(str(ROOT/'scratch_db'));work=OUT/'pure_replay'; work.mkdir(exist_ok=True)
    cache={};rows=[]
    def lookup(q):
        if q not in cache:cache[q]=client.search_component(q,expected_query=q)
        return cache[q]
    for f in sorted(files):
        rec=read(f);m,t=rec['model'],rec['task'];prior=read(f.parent/'retrieved.json')
        folder=work/m/t;folder.mkdir(exist_ok=True,parents=True)
        selection=Selection(req[t],lookup)
        results=selection.search([x['query'] for x in prior]);items=[];diff=0;invalid=0
        for i,(x,y) in enumerate(zip(results,prior),1):
            part=x['component'];old=y['result'];old_id=old['data']['lib_id'] if old['status']=='success' else None
            diff+=old_id!=(part or {}).get('lib_id')
            choice=dict(uid=f'PART{i}',option=x['option'],lib_id=(part or {}).get('lib_id'))
            if part:items.append(choice)
            else:
                try:selection.bind([choice])
                except ValueError:invalid+=1
                else:raise AssertionError('empty library response accepted')
        (folder/'tool.json').write_text(json.dumps(selection.messages,indent=2))
        assert not any(label in json.dumps(selection.messages) for label in ('golden_components','selected_index','component_recall','Planner elaboration:'))
        plan,data,bound=selection.bind(items)
        route=downstream(CASES[t],plan,data,bound,folder) if t in CASES else ''
        rows.append(dict(model=m,task=t,source='no_elaboration_queries',queries=len(results),rejected=invalid,changed_ids=diff,bindings=len(bound),typed=sum(bool(x['spice_reference']) for x in bound),route=route))
    assert len(rows)==300 and len({(r['model'],r['task']) for r in rows})==300
    (work/'lookup.json').write_text(json.dumps(cache))
    write('pure_replay.csv',rows)
    print('distinct',len(cache),'routes',Counter(x['route'] for x in rows),{k:sum(x[k] for x in rows) for k in ('queries','rejected','changed_ids','bindings','typed')},file=sys.stderr)

if __name__=='__main__':
    with (OUT/'pure_catalog.log').open('w') as log,contextlib.redirect_stdout(log):replay()
