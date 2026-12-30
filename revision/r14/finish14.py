"""Wait for the immutable first pass, run offline checks; never initiate a new generation."""

from check14 import ROOT, SRC
import subprocess, sys, time

while not (ROOT / "held/done.json").exists():
    if (ROOT / "STOP").exists():
        raise RuntimeError("stopped")
    time.sleep(5)
for script in ("audit14", "process14", "replay14"):
    with (ROOT / (script + ".log")).open("x") as f:
        subprocess.run(
            [sys.executable, "-B", str(SRC / (script + ".py"))],
            stdout=f,
            stderr=subprocess.STDOUT,
            check=True,
        )
    print(script, "complete", flush=True)
