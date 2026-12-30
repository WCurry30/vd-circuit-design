"""Keep prior snapshots including any newly returned responses. Unlock only known gaps."""
import os,time,subprocess
os.environ['EDA_API_TIMEOUT']='900'
import run17 as r
from run17 import ROOT,OUT,read,save,sys
assert r.STOP.exists() and sys.argv[1:]==['--recover'] and 'Traceback' in (ROOT/'recovery.log').read_text()
saved=ROOT/'interrupted_timeout';pending=ROOT/'interrupted_local';tested=read(ROOT/'rewindtimeout/verified.json')
assert tested['answers']==740 and tested['complete']==192
incomplete=[ROOT/'qwen38'/k/t for k,t in r.missing() if not (ROOT/'qwen38'/k/t/'meter.json').is_file()]
assert sorted({(ROOT/n).parents[1] for n in tested['next_requests']})==sorted(incomplete)
assert all(read(f)['error'] in ('APITimeoutError','AssertionError') for f in (ROOT/'qwen38').rglob('transport.json'))
extra=ROOT/'awaited'
from stream17 import stream
pending.mkdir()
for path in incomplete:
    dest=pending/path.relative_to(ROOT);dest.parent.mkdir(exist_ok=True,parents=True);path.rename(dest)
r.STOP.rename(pending/'STOP');original=r.fetch
def recover(meter,folder,row,req,readonly):
    meter.read_only=readonly
    assert not readonly and not r.STOP.exists()
    sources=[p/folder.relative_to(ROOT) for p in (saved,pending,extra)]
    if (sources[-1]/'request.json').exists():
        while subprocess.run(['tmux','has-session','-t','=eda17_awaited'],capture_output=True).returncode==0 and not (sources[-1]/'timing.json').exists():time.sleep(3)
        assert (sources[-1]/'timing.json').exists() or read(sources[-1]/'transport.json')['error']=='APITimeoutError'
    for old in sources:
        if (old/'request.json').exists():assert read(old/'request.json')==req
    for old in sources:
        if (old/'response.json').exists():
            meter.reuse_roots=[str(old.parents[2].relative_to(OUT))]
            meter.read_only=True;reply=r.b.original(meter,folder,row,req);assert reply is not None;return reply
    meter.reuse_roots=[]
    assert r.b.original(meter,folder,row,req) is None
    send=meter.send
    def transmit(**kw):
        assert kw==req and not r.STOP.exists()
        meter.send=send
        if not any((x/'transport.json').exists() and read(x/'transport.json')['error']=='APITimeoutError' for x in sources):
            try:return send(**kw,timeout=190)
            except Exception as exc:
                if type(exc).__name__!='APITimeoutError':raise
                save(folder/'retry_1.json',dict(error='APITimeoutError',status=None,unmetered=True))
        return stream(send,folder,req)
    meter.send=transmit
r.fetch=recover;r.run('qwen38',False,3)
for base in (saved,pending,extra):
    for old in base.rglob('response.json'):
        for name in ('request.json','response.json','meter.json','timing.json'):
            assert read(old.parent/name)==read(ROOT/old.parent.relative_to(base)/name)
print('RESTORED')
