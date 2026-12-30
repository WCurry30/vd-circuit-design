"""Inspect the first AnalogCoder feedback draft without changing programs or scores."""
import csv,sqlite3,sys,json,re,tarfile,collections
from pathlib import Path
p=Path(__file__).resolve().parent
c=sqlite3.connect((p/'combined/replay.sqlite').as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row
items=[]
with tarfile.open(p/'r17_archive.tar.gz') as arc:
 for r in c.execute("select trial_id,model,evidence,first,effective,stage,meter from trials join trace using(trial_id) where arm='feedback' and slot='generation_1' order by trial_id"):
  record=json.load(arc.extractfile(r['evidence']+'/history.json'))[0];assert record['passed']==bool(r['first']);txt=record['feedback'].strip();cut=json.loads(r['meter'])['finish']=='length'
  if record['deck']:kind='first_pass' if r['first'] else 'deck_rejected'
  elif re.search(r"NameError: name '(kΩ|Ω|k_ohm|ohm)' is not defined",txt):kind='undefined_ohm_unit'
  elif 'required fenced code block' in txt:kind='missing_code_block'
  else:kind='other_no_deck'
  items.append(dict(trial_id=r['trial_id'],model=r['model'],kind=kind,truncated=int(cut),effective=r['effective'],error=txt.splitlines()[-1][:140] if not record['deck'] and txt else '',source=r['evidence']+'/history.json'))
assert len(items)==180
print(collections.Counter((x['model'],x['kind'],x['truncated']) for x in items));print(collections.Counter((x['kind'],x['effective']) for x in items if x['model']=='qwen38'))
if '--stage' in sys.argv:
 with (p/'first_feedback.csv').open('x',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(items[0]));w.writeheader();w.writerows(items)
