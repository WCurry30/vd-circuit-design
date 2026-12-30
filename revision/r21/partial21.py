"""Replay only already closed groups during a billing stop. Cannot initiate live calls."""
from patch import ROOT,read,runner,r6_run,r4_paired,plan_full,export
from pathlib import Path
import sys,fcntl
assert sys.argv[2]=='replay'
tag=sys.argv[1]
closed=[job for job in read(ROOT/'scope.json')['jobs'][tag] if (ROOT/tag/'live/main'/job[0]/job[1]/'meter.json').is_file()]
with (ROOT/'offline.lock').open('a') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX)
    runner.ROOT=ROOT
    r6_run.plan_full=plan_full
    r4_paired.export=export
    runner.init(tag,'replay')
    with runner.ThreadPoolExecutor(3) as pool:
        list(pool.map(runner.work,closed))
    assert not runner.stop.exists()
    print('CHECKED',tag,len(closed),'closed groups',sum(len(j[2]) for j in closed),'trajectories')
