from route19 import *
old=json.loads((ROOT/'protocol.json').read_text());probe=json.loads((ROOT/'gpt55_probe.json').read_text());assert probe['result']['model']=='gpt-5.5-2026-04-23'
parent=json.loads((ROOT.parent/'revised18/protocol.json').read_text());assert parent['snapshot']=='gpt-5.5-2026-04-24'
old['jobs']['gpt55']=old['jobs']['qwen36'];old.update(routes=URL,snapshot={'gpt55':probe['result']['model'],'gpt4o':'gpt-4o-2024-08-06'},notes='Supersedes provisional slot allocation only. 900 main and 360 ablation rows from R17. Both source identifiers are preserved. The prior R18 GPT slice is a separate snapshot. R19 adds 1620 slots, including 40 replacements. Same R14 prompts, seeds and evaluator, one run per slot, independently stop after acceptance or three generations. No repeat selection. GPT-4o generic alias is retained only on matching responses and pinned thereafter. GPT-5.5 via Packy only.')
with (ROOT/'aligned.json').open('x') as f:json.dump(old,f,indent=2)
