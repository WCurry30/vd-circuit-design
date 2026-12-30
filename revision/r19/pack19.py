"""Local private recovery bundle. R17 and R18 remain separately archived."""
from pathlib import Path
import sys,re,os,tarfile,sqlite3,json,csv,time
src=Path(__file__).resolve().parent;out=src.parents[1]/'experiment_results/todaes';root=out/'revised19';base=root/sys.argv[1]
assert (base/'terminal_summary.csv').exists() and (base/'failures.csv').exists()
con=sqlite3.connect((base/'replay.sqlite').as_uri()+'?mode=ro',uri=True)
files={}
def add(f):
    assert f.is_file() and not f.is_symlink() and '.env' not in f.name
    if f.is_relative_to(src):name='scripts/'+f.name
    else:name=f.relative_to(out).as_posix()
    assert name not in files;files[name]=f
for f in src.glob('*.py'):add(f)
for f in root.glob('*.json'):add(f)
for name in ['matrix.csv','selection_matrix.csv']:add(root/name)
for f in (root/'boundary_check').rglob('*'):
    if f.suffix in ('.json','.cir'):add(f)
for f in base.iterdir():
    if f.suffix in ('.sqlite','.csv','.json'):add(f)
for tag in json.loads((root/'resumed.json').read_text())['jobs']:
    home=root/tag
    if base.name=='combined':assert (home/'score/drift.json').exists() and not (home/'STOP').exists() and not (home/'REPLAY_STOP').exists()
    for d in home.iterdir():
        if not d.is_dir() or not (d.name.startswith('interrupted_') or d.name in ('live','score','replay')):continue
        for parents,dirs,names in os.walk(d,followlinks=False):
            dirs[:]=[x for x in dirs if x not in ('sandbox','scratch_db','__pycache__') and not x.startswith('.')]
            for n in names:
                f=Path(parents)/n
                if d.name=='replay' or d.name.startswith('interrupted_replay'):
                    if 'selection' not in f.parts or n not in ('lookup_drift.json','retrieved.json','candidates.json','plan.json','decision.json'):continue
                if f.suffix in ('.json','.jsonl','.kicad_sch','.xml','.cir','.csv') or n=='STOP':add(f)
for f in [out/'revised17/selection/design.json',out/'revised16/baseline_protocol.json',out/'revised14/patch12/qualify/protocol.json']: add(f)
count=0
for rid,d in con.execute("select distinct response_id,source from (select response_id,source from calls union select response_id,source from aux_calls) where source like 'revised19/%'"):
    assert all(d+'/'+n+'.json' in files for n in ('request','response','meter','upstream','wire'))
    assert json.loads(files[d+'/response.json'].read_bytes())['id']==rid;count+=1
con.close()
print('Indexed',len(files),'files and',count,'new response sources')
pat=re.compile(rb'\bsk-[A-Za-z0-9_-]{24,}|Bearer [A-Za-z0-9_-]{24,}',re.I)
name=root/('r19_'+base.name+'.tar.gz');tmp=name.with_suffix('.part')
assert not name.exists()
with tarfile.open(tmp,'x:gz',compresslevel=3) as arc:
    for key,f in sorted(files.items()):
        with f.open('rb') as h:
            tail=b''
            while block:=h.read(1024*1024):
                assert not pat.search(tail+block),key
                tail=block[-128:]
        arc.add(f,arcname=key,recursive=False)
tmp.rename(name);print('COMPLETE',name.name,name.stat().st_size)
