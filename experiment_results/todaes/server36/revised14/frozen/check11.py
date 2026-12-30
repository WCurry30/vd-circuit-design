from repair import update, propose
from r8_run import OUT, read, save
from r9_summary import write
import math, subprocess

base = OUT / "revised11"
req = "Unity gain Butterworth low pass"
metric = "cutoff_freq_hz"
results = []
for f in (137, 933, 7149):
    for ratio in (0.4, 1, 3.5):
        for flip in (0, 1):
            a, b = ("NX", "T3") if flip else ("U", "V")
            r1 = 4700
            r2 = ratio * r1
            dev = [
                "Va p 0 10",
                "Vb n 0 -10",
                "Vhi IN 0 AC 1",
                f"RA IN {a} {r1}",
                f"RB {a} {b} {r2}",
                f"CP {a} 0 2n",
                f"CQ {b} OUT 8n",
                f"Xf {b} OUT p n OUT LM2904",
            ]
            if flip:
                for i in range(3, 7):
                    name, m, n, v = dev[i].split()
                    dev[i] = f"{name}x {n} {m} {v}"
                dev.reverse()
            text = "\n".join(dev)
            p = propose(text, req, metric, f)
            assert p and not p["check_rails"]
            for variant in [
                text + "\nRX " + a + " 0 50k",
                text + "\nCC OUT 0 1n",
                text.replace("OUT p n", "Y p n"),
                text.replace("LM2904", "unknown"),
                text.replace("4700", "0"),
                text + "\nRX OUT " + b + " 10k",
            ]:
                assert propose(variant, req, metric, f) is None
            for other in [
                "unity gain Bessel low pass",
                "Butterworth high-pass",
                "low pass",
                "Butterworth low-pass gain of 4",
            ]:
                assert not propose(text, other, metric, f)
            notes = {"bias_OUT": "wrong", "bias_" + b: "retain"}
            assert list(update(text, req, dict(metric=metric, value=f), notes, True)[0]) == ["bias_" + b]
            deck = (
                ["* ideal buffer validation"]
                + [d for d in dev if d[0] not in "XC"]
                + [f"{d['c']} {' '.join(d['ports'])} {d['proposal']:.7g}" for d in p["parts"]]
                + [
                    f"Ebuf OUT 0 {b} 0 1",
                    ".control",
                    f"ac dec 1 {f / 10} {f * 10}",
                    "set numdgt=15",
                    "wrdata amp.dat mag(v(out))",
                    ".endc",
                    ".end",
                ]
            )
            path = base / "checks" / str(len(results))
            path.mkdir(parents=True)
            (path / "test.cir").write_text("\n".join(deck) + "\n")
            subprocess.run(
                ["ngspice", "-b", "-o", "log", "test.cir"], cwd=path, stdout=subprocess.DEVNULL, timeout=10
            )
            pts = [list(map(float, l.split())) for l in (path / "amp.dat").read_text().splitlines()]
            err = max(abs(y - 1 / math.sqrt(1 + (x / f) ** 4)) for x, y in pts)
            assert len(pts) == 3 and err < 1e-6
            results.append(dict(fc=f, ratio=ratio, flip=flip, error=err))
write(base / "validation.csv", results)
cap = lambda name: sum(4 - v["start"] for v in read(base / name).values())
a, b = map(cap, ("selection.json", "bias_selection.json"))
assert a + b <= 40
save(
    base / "policy.json",
    dict(
        main=a,
        bias=b,
        live_limit=a,
        total_max=a + b,
        model="deepseek-ai/DeepSeek-V4-Flash",
        control="template_only, 300 development trials. Additional bias arm removes only false alerts. Main arm also reports role-specific endpoint and capacitor deltas, checks missing direct rails and repeats on mismatch. Independent sampling unchanged.",
        selection="All four feedback arms, first changed repair only, including earlier successes. No new prep, draft or fourth attempt. Same public cutoff, seed, joint gate and independent early stopping. Never write edits to generated deck.",
        metrics="Actual next netlist by endpoints, 5% capacitance and unchanged R. Main cost includes preparation. Separate marginal charges for bias-only. Exploratory comparison by task, no holdouts.",
    ),
)
print("validated", len(results), a, b)
