"""Only run after explicit confirmation that billing has recovered. Preserve interrupted attempts."""
import run17 as r
from run17 import ROOT,OUT,read,save,sys
if __name__=='__main__':
    assert sys.argv[1:]==['--billing-restored'] and r.STOP.exists()
    saved=ROOT/'interrupted402';snap=read(ROOT/'billing_stop/checkpoint.json');tested=read(ROOT/'rewind/verified.json')
    assert (ROOT/'billing_stop/checkpoint.tar.gz').is_file() and tested['answers']==snap['qwen38']['answers']
    incomplete=[ROOT/'qwen38'/k/t for k,t in r.missing() if not (ROOT/'qwen38'/k/t/'meter.json').is_file()]
    assert sorted({(ROOT/n).parents[1] for n in tested['next_requests']})==sorted(incomplete)
    assert all((ROOT/n/'request.json').is_file() and not (ROOT/n/'response.json').exists() for n in tested['next_requests'])
    saved.mkdir()
    for path in incomplete:
        dest=saved/path.relative_to(ROOT);dest.parent.mkdir(exist_ok=True,parents=True);path.rename(dest)
    r.STOP.rename(saved/'STOP');original=r.fetch
    def recover(meter,folder,row,req,readonly):
        old=saved/folder.relative_to(ROOT)
        if (old/'request.json').exists():assert read(old/'request.json')==req
        if (old/'response.json').exists():
            meter.reuse_roots=[str((saved/'qwen38'/meter.root.name).relative_to(OUT))]
            meter.read_only=True;reply=r.b.original(meter,folder,row,req);assert reply is not None;return reply
        meter.reuse_roots=[]
        return original(meter,folder,row,req,readonly)
    r.fetch=recover;r.run('qwen38',False,3)
    for old in saved.rglob('response.json'):
        for name in ('request.json','response.json','meter.json','timing.json'):
            assert read(old.parent/name)==read(ROOT/old.parent.relative_to(saved)/name)
