from check14 import ROOT
from summary14 import aggregate
from merge14 import build
from report14 import run
from stages14 import run as phases

aggregate(ROOT, ROOT / "results", ["1"], True)
build(ROOT, ROOT / "unified")
run(ROOT, ROOT / "diagnostics")
phases(ROOT, ROOT / "accounting")
