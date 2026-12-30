from pathlib import Path

p = Path(__file__).resolve().parent / "development"
f = p / "benchmark_structure.py"
s = f.read_text()
i = s.index("\n", s.index("def topology_checks("))
s = (
    s[:i]
    + """
    from transfer14 import SCOPES, checks as transfer_checks
    if topology in SCOPES:
        return transfer_checks(deck, topology)"""
    + s[i:]
)
f.write_text(s)
f = p / "unified_benchmark.py"
s = f.read_text().replace("'degenerated_ce', 'two_ce'", "'degenerated_ce', 'two_ce', 'common_collector'")
f.write_text(s)
