from chain19 import ROOT,sys,chain,Path,time
import shutil
model,session,phase,runid=sys.argv[1:]
home=ROOT/model
if (home/'REPLAY_STOP').exists():
    old=home/('interrupted_replay_'+runid);old.mkdir()
    for p in (home/'replay').glob('*/*/*'):
        if p.parts[-3] not in ('selection','main','direct','spicepilot') or not p.is_dir() or (p/'meter.json').exists():continue
        q=old/p.relative_to(home/'replay');q.parent.mkdir(exist_ok=True,parents=True);p.rename(q)
    (home/'REPLAY_STOP').rename(old/'REPLAY_STOP')
while int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])<2300000:time.sleep(20)
chain(model,session,phase,runid)
