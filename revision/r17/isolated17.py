"""Recreate the index state from an independent pre-run copy, not the shared working database."""
import run17,sys,shutil,runpy,sqlite3
from pathlib import Path
from run17 import ROOT,save,read,b,r6_run,revised_catalog
mode,tag=sys.argv[1:3];assert mode in ('selection','scores','v32','qwen38','probe')
target=ROOT/'indexes'/tag;target.mkdir(parents=True)
shutil.copytree(b.ROOT/'scratch_db',target/'scratch_db')
def state():
    c=sqlite3.connect('file:'+str(target/'scratch_db/chroma.sqlite3')+'?mode=ro',uri=True)
    res={t:c.execute('select count(*) from '+t).fetchone()[0] for t in ['embeddings','embeddings_queue']};c.close();return res
before=state();factory=r6_run.Catalog
class Isolated(factory):
    def __init__(self):
        revised_catalog.ROOT=target
        super().__init__()
r6_run.Catalog=Isolated
script={'scores':'score17','selection':'recheck17','probe':'probe17'}.get(mode,'run17')
args={'scores':[tag],'selection':[tag, sys.argv[3] if len(sys.argv)>3 else '1'],'probe':[tag]}.get(mode,['verify',mode,'3'])
sys.argv=[script,*args]
try:
    runpy.run_path(str(Path(__file__).with_name(script+'.py')),run_name='__main__')
finally:
    save(target/'status.json',dict(mode=mode,tag=tag,before=before,after=state()))
