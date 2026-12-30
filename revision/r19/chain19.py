"""Serialise memory-heavy replay and offline scoring. Stop on incomplete data."""
from route19 import ROOT,sys,Path,json,time
import subprocess,fcntl
folder=Path(__file__).resolve().parent

def run(script,args,log):
    print('START',script,args,flush=True)
    with (ROOT/log).open('x') as out:
        subprocess.run([sys.executable,'-B','-u',str(folder/(script+'.py')),*args],stdout=out,stderr=subprocess.STDOUT,check=True)
    print('DONE',script,args,flush=True)

def active(session):return subprocess.run(['tmux','has-session','-t','=eda19_'+session],capture_output=True).returncode==0

def chain(tag,session,phase,runid):
    while active(session):time.sleep(15)
    home=ROOT/tag
    assert not (home/'STOP').exists() and ('COMPLETE '+tag+' live '+phase) in (ROOT/(session+'.log')).read_text()
    if phase=='main':
        with (ROOT/'selection.lock').open('a') as handle:
            fcntl.flock(handle,fcntl.LOCK_EX)
            run('run19',[tag,'live','6','selection'],tag+runid+'_selection.log')
    assert not (home/'STOP').exists()
    with (ROOT/'replay.lock').open('a') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX)
        run('run19',[tag,'replay','3','both'],tag+runid+'_replay.log')
        run('score19',[tag,'score'],tag+runid+'_score.log')
    print('VERIFIED',tag)
if __name__=='__main__':chain(*sys.argv[1:])
