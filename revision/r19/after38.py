from chain19 import active,run,ROOT,sys,time
while active('qwen38d'):time.sleep(8)
assert (ROOT/'qwen38/STOP').exists() and 'ReadTimeout' in (ROOT/'qwen38d.log').read_text()
run('restart19',['qwen38'],'restart38.log')
run('run19',['qwen38','live','10','main'],'q38s.log')
print('COMPLETE qwen38 live main')
