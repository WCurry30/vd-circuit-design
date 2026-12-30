"""Shared rules for the second development pilot. All old records remain read-only."""
import csv,re,os,json
from collections import Counter
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from archive import OUT, read, ROOT
from pilot_revised import Meter,REQUEST,PROVIDER,save,redact,normalize,evaluate_text,CASES,TASKS
from revised_policy import statements,R1
from revised_catalog import Catalog
from pilot_parse import parse
from revision_preparation import normalize_plan
from circuit_planner_v import CircuitPlannerFinal
from rank_replay import SentenceTransformer,score_candidate
from shared_spice_evaluator import _spice_number

R2=OUT/'revised2'
LIMITS={'full':(4,3),'pure':(4,3),'feedback':(0,3),'reuse':(1,3),'equal_call':(0,3)}
BOARD='board_highpass_050'


def table(path,items):
    with path.open('x',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=items[0]);writer.writeheader();writer.writerows(items)


class SharedCatalog(Catalog):
    @lru_cache(None)
    def search(self,q):
        q=q.strip();alias=None
        if re.fullmatch('test[ _-]?point',q,re.I):alias='TestPoint'
        match=re.fullmatch(r'([CRL])_(?:\d{1,4})',q)
        if match:alias=match[1]
        socket=re.fullmatch(r'(Conn_\d{2}x\d{2}_Socket)_\d+',q)
        if socket:alias=socket[1]
        literal=self.exact(q) if re.fullmatch(r'[A-Za-z0-9_+.\-]+',q) else None
        if not literal and alias:
            part=self.exact(alias)
            return dict(status='success' if part else 'validation_failed',data=part,route='symbol_alias')
        # A specific fixed-voltage regulator is not interchangeable with its nearest neighbor.
        if not literal and re.fullmatch(r'[a-z]{2,6}\d{3,6}[a-z]*[-_]\d+\.\d+V?',q,re.I):
            return dict(status='validation_failed',data=None,route='unverified_regulator')
        return super().search(q)


def title(text):
    # Only accept descriptive headings with a circuit noun, a non-value fourth
    # field and no continuation. Device names, valid values and sources survive.
    lines=text.splitlines(keepends=True)
    if not lines:return text
    first=lines[0].strip();fields=first.split()
    if len(fields)<4 or not re.fullmatch(r'[A-Za-z][\w .+~\-]*',first):return text
    if not re.search(r'\b(?:amplifier|filter|reference|regulator|preamplifier|circuit)\b',first,re.I):return text
    if not re.fullmatch('[A-Za-z][a-zA-Z-]+',fields[0]):return text
    if fields[0][0].upper() in 'QXMD':return text
    if fields[0][0].upper() in 'VI' and fields[3].upper() in {'DC','AC','SINE','PULSE','PWL','EXP','SIN'}:return text
    try:_spice_number(fields[3]);return text
    except ValueError:pass
    if not re.fullmatch('[A-Za-z-]+',fields[3]):return text
    nxt=next((v.strip() for v in lines[1:] if v.strip() and not v.strip().startswith('*')),'')
    if not re.match(r'(?i)^[RCLDQMXVI]\S*\s+\S+\s+\S+\s+\S+',nxt):return text
    return '* '+text


def wiring(text):
    try:devs=statements(text)
    except ValueError:return []
    nodes=Counter();ports=[];notes=[]
    for d in devs:
        k=d[0][0];n={'X':5,'Q':3,'M':4}.get(k,2)
        if len(d)<n+2:continue
        names=d[1:1+n];nodes.update(names)
        if k in 'RCL' and names[0]==names[1]:notes.append(f'{d[0]} has both ends on {names[0]}; use distinct nodes for the two terminals.')
        if k in 'QXM':ports.extend((d[0],node) for node in names)
    for ref,node in ports:
        if node=='0' or nodes[node]>1:continue
        similar=[k for k in nodes if k.endswith('_'+node) or node.endswith('_'+k)]
        hint=(' Distinct existing nodes: '+', '.join(similar[:4])+'.') if similar else ''
        notes.append(f'{ref} node {node} appears only once. Check terminal connectivity and use identical net names for intended connections.'+hint)
    return notes


def score2(text,case,folder):
    from r8_rules import port
    titled=title(text);adjusted,nets=port(titled,case);clean,mapping,reason=normalize(adjusted,case)
    from r5_rules import dc_feedback
    notes=wiring(clean)
    dc=dc_feedback(clean)
    if dc:notes.insert(0,dc)
    save(folder/'normalization.json',dict(raw=text,normalized=clean,heading=titled!=text,renamed=mapping,net_aliases=nets,unresolved=reason,wiring=notes))
    try:ev=evaluate_text(clean,case,folder/'evaluation').as_dict()
    except ValueError as e:
        if not str(e).startswith('unsupported directive'):raise
        ev=dict(passed=False,failure_stage='parse',detail=str(e))
    if not ev['passed']:
        ev['detail']=redact('\n'.join(notes+[ev.get('detail') or '']))
    save(folder/'score.json',ev)
    return ev


class Ledger(Meter):
    def __init__(self,root,tasks,arms,live):
        super().__init__(root,live);self.tasks=tasks;self.arms=arms
        self.cap=len(tasks)*sum(sum(LIMITS[a]) for a in arms)

    def call(self,task,arm,phase,messages,seed,offline='',**options):
        assert task in self.tasks and arm in self.arms and phase in ('planning','generation')
        n=sum(x['task']==task and x['arm']==arm and x['stage']==phase for x in self.log)
        if n>=LIMITS[arm][int(phase=='generation')] or len(self.log)>=self.cap:raise RuntimeError('budget stop')
        folder=self.root/task/arm/f'{phase}_{n+1}'
        assert set(options)<=dict(temperature=0,max_tokens=0,top_p=0,frequency_penalty=0,response_format=None).keys()
        req=dict(model=REQUEST,messages=messages,seed=seed,extra_body={'enable_thinking':False},temperature=.3,max_tokens=3072)
        req.update(options)
        if re.search(r'/(home|Users)/|sk-[A-Za-z0-9]{16,}',json.dumps(req)):raise RuntimeError('private content')
        save(folder/'request.json',req)
        row=dict(task=task,arm=arm,stage=phase,ordinal=n+1,seed=seed,live=self.live);self.log.append(row)
        if not self.live:
            if not offline:raise ValueError('missing replay input')
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=offline),finish_reason='stop')])
        from r8_cache import restored
        cached=restored(self,folder,row,req)
        if cached is not None:return cached
        try:resp=self.send(**req)
        except Exception as exc:
            error=dict(error=type(exc).__name__,status=getattr(exc,'status_code',None));save(folder/'transport.json',error)
            raise RuntimeError('service stop '+str(error)) from None
        data=resp.model_dump(mode='json');save(folder/'response.json',data);u=data['usage']
        if not u or resp.model!=REQUEST or not resp.choices or not resp.choices[0].message.content:raise RuntimeError('provider anomaly')
        hit=u.get('prompt_cache_hit_tokens');hit=(u.get('prompt_tokens_details') or {}).get('cached_tokens') if hit is None else hit
        i,o,total=u['prompt_tokens'],u['completion_tokens'],u['total_tokens']
        if not (i>0 and o>0 and i+o==total and isinstance(hit,int) and 0<=hit<=i and u.get('prompt_cache_miss_tokens',i-hit)==i-hit):raise RuntimeError('usage anomaly')
        row.update(model=resp.model,created=data['created'],input=i,output=o,cached=hit,tokens=total,finish=resp.choices[0].finish_reason)
        save(folder/'meter.json',row);print(task,arm,phase,n+1,'total calls',len(self.log),flush=True)
        return resp


@lru_cache(None)
def encoder():
    path=Path.home()/'.cache/huggingface/hub/models--BAAI--bge-small-zh-v1.5'
    return SentenceTransformer(str(path/'snapshots'/(path/'refs/main').read_text().strip()))


def plan_full(meter,task,req,seed,folder,catalog):
    planner=CircuitPlannerFinal.__new__(CircuitPlannerFinal);planner.prm_model=encoder();planner.usage_records=[]
    planner.system_prompt=planner._build_system_prompt()+'''\n按原需求添加电源和地。无源电路不额外添加电源。每个元件记录写明 uid、search_query、quantity 和 parameters。显式要求的 KiCad 符号使用准确库 ID。'''
    # Capture only the legacy request construction, so provider errors cannot be swallowed.
    prompts=[]
    def capture(**kw):
        prompts.append(kw);return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=req),finish_reason='stop')])
    planner.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=capture)))
    def send():
        kw=prompts.pop();kw.pop('model');kw.pop('extra_body',None)
        return meter.call(task,'full','planning',**kw).choices[0].message.content.strip()
    planner._elaborate_requirement(req,seed=seed);summary=send();candidates=[]
    for i in range(3):
        planner._generate_candidate('Original requirement (binding):\n'+req+'\nComponent-role summary (advisory):\n'+summary,.1*(i+1),seed=seed+i+1)
        answer=send();clean=planner._clean_and_repair_json(answer)
        try:
            data=parse(clean);plan=normalize_plan(data)
            if len(plan['components'])>64 or not all(isinstance(c['search_query'],str) for c in plan['components']):raise ValueError('invalid BOM')
        except (TypeError,ValueError,KeyError) as e:
            candidates.append(dict(index=i,error=type(e).__name__));continue
        value=score_candidate(planner,summary,dict(data=data,cleaned=clean))
        candidates.append(dict(index=i,score=value,plan=plan))
    valid=[c for c in candidates if 'plan' in c];best=max(valid,key=lambda c:c['score']) if valid else None
    save(folder/'candidates.json',dict(summary=summary,candidates=candidates,selected=best['index'] if best else None))
    if not best:return None,None
    plan=best['plan'];plan['elaborated_requirement']='Original user requirement:\n'+req+'\n\nPlanner elaboration:\n'+summary
    parts={}
    for c in plan['components']:
        hit=catalog.search(c['search_query'])['data'];uid=c['uid']
        parts[uid]=dict(hit,uid=uid,planned_value=c['parameters'].get('value',c.get('value',''))) if hit else None
    return plan,parts
