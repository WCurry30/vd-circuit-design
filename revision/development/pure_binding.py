"""Tool interface and offline replay of no-elaboration queries. No new model predictions."""
import sys,json,contextlib,math,re
from collections import Counter
from archive import ROOT, FINAL, OUT, read, write, CASES
from rank_replay import IntelligentRetriever
from budget_replay import EXPERTS,generate,ArchiveClient,RequestCaptured,netlist_engine,MODEL_CONTRACT
from revision_preparation import normalize_plan
from spice_contract import component_bindings
from routing import _normalize_circuit_type
FORMAL=read(ROOT/'experiments/formal_manifest.json')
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
