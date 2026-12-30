"""One bounded recovery after documented queue timeouts; do not proceed on account or model errors."""
from chain19 import ROOT,sys,time,active,run
import json
home=ROOT/'qwen36'
for name in ('q36u','overlap36','hold36u'):
    while active(name):time.sleep(10)
assert (home/'STOP').exists()
issues=list((home/'live').glob('*/*/*/*/*/retry_3.json'));assert issues and all(json.loads(f.read_text()).get('error')=='ReadTimeout' for f in issues)
assert not list((home/'live').glob('*/*/*/*/*/error.json'))
run('restart19',['qwen36'],'restart36V.log')
run('run19',['qwen36','live','8','both'],'q36v.log')
print('COMPLETE qwen36 live both')
