"""Allow Qwen3.8 selection in parallel with direct/reuse. All full electrical plans came from R17."""
from chain19 import active,ROOT,run,fcntl,time,sys,Path
while active('hold32t') or int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])<3200000:time.sleep(15)
with (ROOT/'selection.lock').open('a') as f:
    fcntl.flock(f,fcntl.LOCK_EX)
    if active('q38t') and not (ROOT/'qwen38/STOP').exists():
        run('run19',['qwen38','live','6','selection'],'q38_early.log')
