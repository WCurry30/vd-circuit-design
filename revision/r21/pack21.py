"""Private incremental evidence. Excludes sandbox executables, provider credentials and scratch data."""
from pathlib import Path
import re,tarfile,json,os
src=Path(__file__).resolve().parent
root=src.parents[1]/'experiment_results/todaes/revised21'
assert (root/'combined/increment.csv').exists()
name=root/'r21_combined.tar.gz';tmp=root/'r21_combined.part'
assert not name.exists()
files={}
for p in [src,src.parent/'r20',src.parent/'r19']:
    for f in p.glob('*.py'):files['revision/'+p.name+'/'+f.name]=f
for sub in ['combined','coverage','selection',*json.loads((root/'scope.json').read_text())['jobs']]:
    for d,dirs,names in os.walk(root/sub):
        dirs[:]=[s for s in dirs if s not in ('replay','sandbox','scratch_db','__pycache__')]
        for n in names:
            f=Path(d)/n
            if f.suffix in ('.sqlite','.json','.jsonl','.csv','.log','.kicad_sch','.xml','.cir') or n=='STOP':
                files['revised21/'+str(f.relative_to(root))]=f
for n in ['requests.log','scope.json','matrix.csv','selection_matrix.csv','aigc55.json','resumed.json']:
    files['revised21/'+n]=root/n
pat=re.compile(rb'\bsk-[A-Za-z0-9_-]{24,}|Bearer [A-Za-z0-9_-]{24,}',re.I)
with tarfile.open(tmp,'x:gz',compresslevel=3) as arc:
    for k,f in sorted(files.items()):
        assert not f.is_symlink() and f.is_file() and '.env' not in k
        with f.open('rb') as g:
            tail=b''
            while block:=g.read(1024*1024):
                assert not pat.search(tail+block),k
                tail=block[-128:]
        arc.add(f,arcname=k,recursive=False)
tmp.rename(name);print('COMPLETE',len(files),name.stat().st_size)
