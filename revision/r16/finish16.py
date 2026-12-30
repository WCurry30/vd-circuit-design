"""Only replay archived responses after successful collection, then collate."""

import time, sys, subprocess
from pathlib import Path

src = Path(__file__).resolve().parent
root = src.parents[1] / "experiment_results/todaes/revised16"
for _ in range(180):
    assert not (root / "STOP").exists()
    if len(list((root / "baselines").glob("*/*/*/result.json"))) == 120:
        break
    time.sleep(5)
else:
    raise TimeoutError("incomplete baseline")
subprocess.run([sys.executable, "-B", str(src / "baselines16.py"), "verify", "0", "4"], check=True)
assert len(list((root / "replay/baselines").glob("*/*/*/result.json"))) == 120
subprocess.run([sys.executable, "-B", str(src / "report16.py"), "combined"], check=True)
