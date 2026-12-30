"""Compatible catalog overlay: prioritize explicit identifiers and declared port counts."""
import re,json,sys,contextlib
from collections import Counter,defaultdict
from statistics import mean
from functools import lru_cache
from archive import FINAL, ROOT, read
from rank_replay import IntelligentRetriever,covered
from revised_policy import R1,save_rows
from library_dimensions import dimension
from spice_contract import component_bindings
from paired_stats import bootstrap


def data_of(hit):
    return hit.get('data') if hit and hit.get('status')=='success' else None


def pins(part):return len({p['num'] for p in (part or {}).get('pins',[])})


def requirements(q):
    kind,n=dimension(q)
    if kind=='connector':
        grid=re.search(r'(\d{1,2})\s*[xX×]\s*(\d{1,2})',q)
        a,b=map(int,grid.groups()) if grid else (1,n)
        base=f'{a:02d}x{b:02d}'
        if re.search(r'terminal',q,re.I):return 'Screw_Terminal_'+base,n
        if re.search(r'mounting',q,re.I):return 'Conn_'+base+'_MountingPin',n
        return 'Conn_'+base,n
    if kind=='other':return None,n
    if q in ('R','C','L','D'):return q,2
    text=re.sub('[-_ ]+',' ',q.strip().upper())
    bjt=re.fullmatch(r'(?:TRANSISTOR )?(NPN|PNP)(?: BIPOLAR)?(?: TRANSISTOR)?(?: ([BCE]{3}))?',text)
    if bjt:return 'Q_'+bjt[1]+'_'+(bjt[2] or 'BCE'),3
    mos=re.fullmatch(r'(?:MOSFET )?([NP])(?: CHANNEL MOSFET| CHANNEL|MOS)(?: ([DGS]{3}))?',text)
    if mos:return 'Q_'+mos[1]+'MOS_'+(mos[2] or 'DGS'),3
    return None,None


class Catalog:
    def __init__(self):self.original=IntelligentRetriever(str(ROOT/'scratch_db'))

    @lru_cache(None)
    def exact(self,s):
        if not s:return None
        rows=self.original.collection.get(where={'lib_id':s},include=['metadatas'])['metadatas']
        if len(rows)>1 and s in ('R','C','L','D'):
            rows=[entry for entry in rows if entry['source_library']=='Device.kicad_sym']
        if len(rows)!=1:return None
        return self.original._parse_metadata(rows[0],1.0,s)

    def resolve(self,q,previous,exact=True):
        q=q.strip();target,n=requirements(q)
        choice=previous;method='previous'
        if exact:
            literal=self.exact(q) if re.fullmatch(r'[A-Za-z0-9_.+\-]+',q) else None
            if literal:choice,method=literal,'literal'
            elif target:
                choice=self.exact(target);method='typed' if choice else 'unavailable'
        if n and choice:
            # Separate mechanical mounting pins from electrical contact count.
            contacts={str(p['num']) for p in choice['pins'] if not str(p['num']).upper().startswith('MP')}
            if len(contacts)!=n:return None,'count_conflict'
            if q in ('R','C','L','D') and choice['lib_id']!=q:return None,'family_conflict'
            if dimension(q)[0]=='connector' and not re.search('conn|terminal|header|jst',choice['lib_id'],re.I):return None,'family_conflict'
        return choice,method

    def search(self,q):
        part,method=self.resolve(q,None)
        if not part and method=='previous':
            part,method=self.resolve(q,data_of(self.original.search_component(q,expected_query=q)))
        return dict(status='success' if part else 'validation_failed',data=part,route=method)


def bindings_for(components,retrieved):
    result=component_bindings(components,retrieved)
    for b in result:
        lib=b['library_id'] or ''
        if not lib or re.match(r'(?i)^(?:conn_|screw_terminal|terminalblock|audiojack)',lib):
            b.update(spice_prefix=None,spice_reference=None)
    return result
