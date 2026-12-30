"""Screen explicit pin counts and the C alias across the archived study; do not remap hits."""
import re
from collections import Counter
from archive import FINAL,read,write


def dimension(q):
    if q=='C':return 'C',2
    if not re.search(r'conn|header|terminal|jst|pin',q,re.I):return None,None
    grid=re.search(r'(?<!\d)(\d{1,2})\s*[xX×]\s*(\d{1,2})(?!\d)',q)
    count=re.search(r'(?<!\d)(\d{1,2})[ -]*pins?\b',q,re.I)
    n=int(grid[1])*int(grid[2]) if grid else int(count[1]) if count else 0
    if n<2:return None,None
    return ('connector' if re.search(r'conn|header|terminal|jst',q,re.I) else 'other'),n


def main():
    root=FINAL.parent/'component_studies/component_planning_50'
    files=list((root/'raw_batches').glob('*/results/*/*/*/record.json'))+list((FINAL/'component_records').glob('*/*/*/*/record.json'))
    assert len(files)==1200
    rows=[]
    for f in sorted(files):
        r=read(f)
        for i,x in enumerate(read(f.parent/'retrieved.json')):
            q=x['query'];kind,n=dimension(q)
            if not n:continue
            data=x['result'].get('data') or {};lib=data.get('lib_id')
            pins=len(set(p['num'] for p in data.get('pins',[])))
            rows.append(dict(arm=r['arm'],model=r['model'],task=r['task'],item=i,query=q,kind=kind,expected=n,lib=lib,returned=pins,
                             status='missing' if not lib else 'mismatch' if n!=pins else 'same_count'))
    write('library_dimensions.csv',rows)
    for arm in ('full','no_exact_match','no_rank','no_elaboration'):
        subset=[r for r in rows if r['arm']==arm]
        print(arm,Counter((r['kind'],r['status']) for r in subset))
        wrong=[r for r in subset if r['kind']=='connector' and r['status']=='mismatch']
        print(len(set((r['model'],r['task']) for r in wrong)),len(set(r['task'] for r in wrong)),Counter(r['lib'] for r in wrong))

if __name__=='__main__':main()
