"""Transport recovery after three 420-second read timeouts. Keep every previous metered reply."""
import os
os.environ['EDA_API_TIMEOUT']='900'
import run17 as r
from run17 import ROOT,OUT,read,save,sys
assert r.STOP.exists() and sys.argv[1:]==['--recover']
saved=ROOT/'interrupted_timeout';tested=read(ROOT/'rewindtimeout/verified.json')
assert tested['answers']==740 and tested['complete']==192
incomplete=[ROOT/'qwen38'/k/t for k,t in r.missing() if not (ROOT/'qwen38'/k/t/'meter.json').is_file()]
assert sorted({(ROOT/n).parents[1] for n in tested['next_requests']})==sorted(incomplete)
assert all((ROOT/n/'request.json').is_file() and not (ROOT/n/'response.json').exists() for n in tested['next_requests'])
assert [read(f)['error'] for f in (ROOT/'qwen38').rglob('transport.json')]==['APITimeoutError']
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
    if (old/'transport.json').exists():
        assert not readonly and not r.STOP.exists() and read(old/'transport.json')['error']=='APITimeoutError'
        return r.b.original(meter,folder,row,req)
    return original(meter,folder,row,req,readonly)
r.fetch=recover;r.run('qwen38',False,3)
for old in saved.rglob('response.json'):
    for name in ('request.json','response.json','meter.json','timing.json'):
        assert read(old.parent/name)==read(ROOT/old.parent.relative_to(saved)/name)
print('RESTORED')
