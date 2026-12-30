"""Single-JSON-fence sensitivity: reuse all responses, issue only unspent generation calls."""
import argparse,json,os,re
from types import SimpleNamespace
import pilot_revised as pilot
from pilot_revised import R1
from revised_policy import save_rows

BASE=R1/'pilot_live'
ORIGINAL=pilot.obj


def parse(text):
    blocks=re.findall(r'```json\s*(.*?)```',text,flags=re.I|re.S)
    if len(blocks)>1:raise ValueError('ambiguous selection')
    return ORIGINAL(blocks[0] if blocks else text)
