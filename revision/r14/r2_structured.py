"""Use structured connector evidence only for declared connector components."""
import re
from r2_common import R2,read,table,SharedCatalog,plan_full,save
from library_dimensions import dimension


def connector_query(c):
    q=c['search_query'].strip();params=c.get('parameters') or {}
    if not re.search(r'conn|header|terminal|jst',q,re.I):return q
    s=str(params.get('symbol','')).rsplit(':',1)[-1]
    declared=[x for x in (q,s) if re.fullmatch(r'(?:Conn|Screw_Terminal)_\d{2}x\d{2}(?:_\w+)?',x)]
    counts={n for _,n in (dimension(q),dimension(s)) if n}
    for k in ('pins','pin_count','number_of_pins'):
        if str(params.get(k,'')).isdigit():counts.add(int(params[k]))
    if len(set(declared))>1 or len(counts)>1:return None
    if declared:return declared[0]
    if counts and not dimension(q)[1] and re.fullmatch(r'(?:connector|header)(?:[_ -]generic)?(?:[_ -][\d.]+mm)?',q,re.I):
        n=next(iter(counts));return f'Conn_01x{n:02}' if 1<=n<=99 else None
    return q


def apply_fields(plan,parts,catalog):
    result=dict(parts);changes=[]
    for c in plan['components']:
        q=connector_query(c);uid=c['uid'];old=parts[uid]
        if q==c['search_query']:continue
        part=catalog.search(q)['data'] if q else None
        result[uid]=dict(part,uid=uid,planned_value=c['parameters'].get('value','')) if part else None
        changes.append(dict(uid=uid,query=c['search_query'],structured=q,prior=(old or {}).get('lib_id'),new=(part or {}).get('lib_id')))
    return result,changes


def prepare(meter,task,req,seed,folder,catalog):
    plan,old=plan_full(meter,task,req,seed,folder,catalog)
    if not plan:return None,None
    parts,changes=apply_fields(plan,old,catalog);save(folder/'structured.json',changes)
    return plan,parts

if __name__=='__main__':
    catalog=SharedCatalog();records=[]
    for root in ('board','board_fresh','paired'):
        for f in sorted((R2/root).glob('*/full/plan.json')):
            updated,changes=apply_fields(read(f),read(f.parent/'retrieved.json'),catalog)
            records.extend(dict(source=root,task=f.parents[1].name,**row) for row in changes)
            if root=='board_fresh':assert all(updated[ref]['lib_id']=='Conn_01x02' for ref in ('J1','J2'))
    assert connector_query(dict(search_query='Connector',parameters=dict(symbol='Conn_01x02',pins=3))) is None
    table(R2/'structured.csv',records);print(records)
