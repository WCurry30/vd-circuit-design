"""Prepare blinded plan-choice inputs and replayable AnalogCoder feedback, without model calls."""
import json,random,re
from archive import FINAL, OUT, read, write


def feedback_message(evaluation):
    assert not evaluation['passed']
    body={k:evaluation.get(k) for k in ('failure_stage','metric','measured','target','tolerance','detail')}
    # Preserve diagnostics but not absolute host paths or per-trial routing.
    text=re.sub(r'/(?:home|Users|tmp|private)/[^\s"\\]+','[artifact]',json.dumps(body,ensure_ascii=False))
    return {'role':'user','content':('The shared circuit evaluation failed. Use the following measurements and diagnostics to correct the design. '
            'Preserve the specified interface, fixed models, and requested topology. Return the complete corrected PySpice program in one Python code block.\n'+text)}
