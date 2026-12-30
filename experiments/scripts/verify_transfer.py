"""Run the 30 original new-topology controls with the shared Ngspice evaluator."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "revision/development"))
from unified_benchmark import ROOT, evaluate_candidate

source = ROOT / "held14"
cases = json.loads((source / "requirements.json").read_text())
assert len(cases) == 10 and sum(len(c["checks"]) for c in cases.values()) == 26
with TemporaryDirectory() as tmp:
    for task, case in cases.items():
        for kind in ("positive", "wiring_error", "value_error"):
            result = evaluate_candidate(source / task / kind / "control.cir", case, Path(tmp) / task / kind)
            assert result.passed == (kind == "positive"), (task, kind, result.detail)
print("10/10 references accepted, 20/20 negative controls rejected across 26 electrical conditions.")
