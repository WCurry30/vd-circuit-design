"""Wait for the live process to close, then replay under a separate, no-network index copy."""
import time,sys,subprocess
from pathlib import Path
src=Path(__file__).resolve().parent
root=src.parents[1]/'experiment_results/todaes/revised17'
tag=sys.argv[1]; assert tag in ('v32','qwen38')
log=root/('v32.log' if tag=='v32' else 'resume.log')
while not (root/'STOP').exists():
    if 'COMPLETE '+tag+' False' in log.read_text():break
    if 'Traceback (most recent call last)' in log.read_text():raise RuntimeError('check collector')
    time.sleep(8)
assert not (root/'STOP').exists()
assert len(list((root/tag).glob('*/*/*/result.json')))==200
subprocess.run([sys.executable,'-u','-B',str(src/'isolated17.py'),tag,tag+'_offline'],check=True)
assert len(list((root/'replay'/tag).glob('*/*/*/result.json')))==200
print('VERIFIED',tag)
