"""Replay only fully metered groups. Never open a provider connection."""
from chain19 import ROOT,run,fcntl,sys
if __name__=='__main__':
    with (ROOT/'replay.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        for tag in sys.argv[2:]:
            run('offline19',[tag,'replay','3','main' if tag in ('qwen38','v32') else 'both'],tag+'_'+sys.argv[1]+'.log')
