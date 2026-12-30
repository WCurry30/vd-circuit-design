"""Offline sensitivity only. Never substitute diagnostic results for model outputs."""

from r2_common import CASES, read, save, score2, table
from r4_loop import R4


def main():
    root = R4 / "dc_path"
    root.mkdir()
    task = "eda_007"
    save(
        root / "protocol.json",
        dict(
            post_hoc=True,
            scored=False,
            hypothesis="Does a high-impedance DC path resolve the floating output, and is it sufficient without changing bias?",
            path="OUT to 0",
            resistance=["open", "1G", "100Meg"],
        ),
    )
    results = []
    for origin, n in [("paired", 1), ("open", 2)]:
        src = R4 / origin / task / "feedback"
        original = read(src / "history.json")[n - 1]["deck"]
        assert [s for s in original.splitlines() if "OUT" in s.upper().split()] == [
            "C2 Collector OUT 10uF"
        ]
        for r in ["open", "1G", "100Meg"]:
            loc = root / origin / r
            text = original if r == "open" else original.rstrip() + f"\nRDIAG OUT 0 {r}\n"
            ev = score2(text, CASES[task], loc)
            if r == "open":
                ref = read(src / f"attempt_{n}/score.json")
                assert (ev["passed"], ev["measured"]) == (ref["passed"], ref["measured"])
            folder = loc / "evaluation"
            bias = read(folder / "bias_01/report.json")
            log = (folder / "conditions/condition_01/ngspice.log").read_text().lower()
            results.append(
                dict(
                    source=str(src.relative_to(R4)),
                    attempt=n,
                    shunt=r,
                    bias=bias["status"],
                    singular="singular matrix" in log,
                    gain=ev["measured"],
                    joint=ev["passed"],
                    included_in_scores=False,
                )
            )
    table(R4 / "dc_path.csv", results)


if __name__ == "__main__":
    main()
