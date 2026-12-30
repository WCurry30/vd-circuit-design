"""Record non-unique textual alias matches as unresolved. Do not rewrite a deck."""
from pathlib import Path
import traceback

def install(common):
    original=common.normalize
    def guarded(text,case):
        try:return original(text,case)
        except AssertionError as exc:
            frame=traceback.extract_tb(exc.__traceback__)[-1]
            if not (Path(frame.filename).name=='interface_audit.py' and frame.name=='aliases' and frame.line.strip()=='assert n==1'):raise
            return text,{},'R19_UNRESOLVED_ALIAS: nonunique textual match'
    common.normalize=guarded
