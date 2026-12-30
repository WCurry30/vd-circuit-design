"""Direct and SPICEPilot prompt adapter, unchanged independent attempts; R14 public PySpice bridge."""

from run16 import ROOT, PRO, CASES, read, save, frozen, install, cached, r8_cache, r6_run, sys, r2_common
from archive import trials, FINAL
from r3_synthesis import Timed
from r4_adapter import export, SYNTAX
from generation_adapters import _extract_code
from pilot_revised import FORMAL

ARMS = ("direct", "spicepilot")


def setup():
    assert frozen() == 229
    slots = []
    for (model, t, k, a), d, old, _ in trials():
        if model != "v4" or a not in ARMS:
            continue
        c = CASES[t]
        prompt = read(d / "attempt_1/prompt.json")
        body = prompt[1]["content"]
        assert all(
            s in body
            for s in [c["user_requirement"], c["interface"], FORMAL["public_topology_scope"][c["topology"]]]
        )
        for f in d.glob("calls/call_*/request.json"):
            oldreq = read(f)
            assert prompt == oldreq["messages"] and oldreq["model"] != PRO["model"]
        if a == "spicepilot":
            prompt[1]["content"] += SYNTAX
        slots.append(dict(k=str(k), t=t, a=a, source=str(d.relative_to(FINAL)), messages=prompt))
    assert len(slots) == len({(r["t"], r["k"], r["a"]) for r in slots}) == 120
    slots.sort(key=lambda x: (x["k"], x["t"], x["a"]))
    save(
        ROOT / "baseline_protocol.json",
        dict(
            slots=slots,
            policy="V4 submission messages and R14 route, seeds and scoring. For SPICEPilot append the same public PySpice calling convention and use the same sandbox adapter as feedback. Fixed prompt throughout; no failure feedback, private guidance, preparation, cleanup or cell reuse. Stop at first joint acceptance or three attempts; same transport rule as variants.",
        ),
    )


def run(r, verify):
    k, t, a = (r[s] for s in ["k", "t", "a"])
    p = PRO["blocks"][k]
    seed = p["seeds"][t]
    rel = f"baselines/{k}"
    root = ROOT / ("replay" if verify else ".") / rel
    d = root / t / a
    d.mkdir(parents=True)
    meter = Timed(root, [t], [a], True)
    meter.reuse_roots = ["revised16/" + rel] if verify else []

    def guard(mm, slot, row, req):
        assert (
            req["messages"] == r["messages"]
            and req["seed"] == seed + row["ordinal"] - 1
            and req["model"] == PRO["model"]
        )
        return cached(mm, slot, row, req, verify)

    r8_cache.restored = guard
    h = []
    for j in range(1, 4):
        w = d / f"attempt_{j}"
        w.mkdir()
        resp = meter.call(t, a, "generation", r["messages"], seed + j - 1)
        ans = resp.choices[0].message.content
        try:
            text = _extract_code(ans, "(?:spice|sp)") if a == "direct" else export(ans, [], w)[0]
        except (ValueError, KeyError, TypeError) as exc:
            text = None
            passed = False
            msg = r2_common.redact(str(exc))[:240]
        else:
            ev = r2_common.score2(text, CASES[t], w)
            passed = ev["passed"]
            msg = r2_common.redact(ev.get("detail") or "")
        h.append(dict(attempt=j, deck=text, feedback=msg, passed=passed))
        if passed:
            break
    save(d / "history.json", h)
    save(d / "result.json", r6_run.result(t, a, h))
    if verify:
        ref = ROOT / rel / t / a
        for f in ["history.json", "result.json"]:
            assert read(ref / f) == read(d / f), (ref, f)
    print("DONE", k, t, a, len(h), passed, flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "setup":
        setup()
    else:
        assert sys.argv[1] in ("run", "verify")
        install()
        r2_common.LIMITS.update({a: (0, 3) for a in ARMS})
        for r in read(ROOT / "baseline_protocol.json")["slots"][int(sys.argv[2]) :: int(sys.argv[3])]:
            if (ROOT / "STOP").exists():
                break
            try:
                run(r, sys.argv[1] == "verify")
            except Exception:
                (ROOT / "STOP").touch()
                raise
