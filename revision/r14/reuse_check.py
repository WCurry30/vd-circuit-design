"""Reconstruct the first request, never send it. The probe does not score any variants."""

from check14 import ROOT, OUT, CASES, read, write, frozen
from copy import deepcopy
from tempfile import TemporaryDirectory
from pathlib import Path
import method12, r6_run, revised_catalog, sys, json, re, difflib
from r8_rules import rail_plan, constrain
from r8_run import REQUEST


class Captured(Exception):
    pass


class Capture:
    def __init__(self, folder):
        self.folder = folder

    def call(self, t, arm, phase, messages, seed):
        assert phase == "generation" and arm == "full"
        policy = rail_plan(read(self.folder / "plan.json"), CASES[t]["user_requirement"])
        messages[0]["content"] = constrain(messages[0]["content"], policy)
        self.req = dict(
            model=REQUEST,
            messages=messages,
            seed=seed,
            extra_body={"enable_thinking": False},
            temperature=0.3,
            max_tokens=3072,
        )
        raise Captured()


frozen()
method12.install()
revised_catalog.ROOT = ROOT
base = ROOT / "patch12"
dest = ROOT / sys.argv[1]
dest.mkdir()
cat = r6_run.Catalog()
rows = []
prior = []
for k, p in read(base / "qualify/protocol.json")["blocks"].items():
    for t in p["tasks"]:
        rel = Path("main") / k / t / "full"
        src = base / rel
        cs = read(src / "candidates.json")
        idx = cs["selected"]
        assert idx in (0, 1)
        req = CASES[t]["user_requirement"]
        old = read(src / "generation_1/request.json")
        c = cs["candidates"]
        assert len(c) == 2 and all("plan" in z for z in c)
        for probe in [
            "original",
            "first_candidate",
            "similarity",
            "omit_summary_at_synthesis",
            "omit_lookup",
            "omit_preparation",
        ]:
            pick = (
                0
                if probe == "first_candidate"
                else read(src / "decision.json")["old"]
                if probe == "similarity"
                else idx
            )
            plan = deepcopy(c[pick]["plan"])
            data = cat.parts(plan)
            plan["elaborated_requirement"] = (
                "Original user requirement:\n" + req + "\n\nPlanner elaboration:\n" + cs["summary"]
            )
            if probe in ("omit_summary_at_synthesis", "omit_preparation"):
                plan["elaborated_requirement"] = req
            if probe in ("omit_lookup", "omit_preparation"):
                data = {}
            if probe == "omit_preparation":
                plan["components"] = []
            with TemporaryDirectory() as work:
                d = Path(work)
                cap = Capture(d)
                try:
                    r6_run.synth(cap, t, "full", p["seeds"][t], d, plan, data, None)
                except Captured:
                    pass
                else:
                    raise RuntimeError("not captured")
                same = cap.req == old
                if probe == "original":
                    assert same, (k, t)
                match = ""
                for version in [base] + [OUT / f"revised{i}" for i in (12, 11, 10, 9, 8)]:
                    slot = version / rel / "generation_1"
                    f = slot / "request.json"
                    if f.exists() and read(f) == cap.req and (slot / "response.json").exists():
                        match = str(slot.relative_to(OUT))
                        break
                rows.append(
                    dict(
                        trial_id=str(rel),
                        variant=probe,
                        selected=pick,
                        equal_to_full=int(same),
                        same_arm_first_request=match,
                        paid_if_no_other_cache=int(not match),
                    )
                )
write(dest / "requests.csv", rows)
summary = []
for k in dict.fromkeys(x["variant"] for x in rows):
    g = [x for x in rows if x["variant"] == k]
    n = sum(x["equal_to_full"] for x in g)
    need = sum(r["paid_if_no_other_cache"] for r in g)
    summary.append(dict(variant=k, n=len(g), unchanged=n, other_prior=len(g) - n - need, unmatched=need))
write(dest / "cost_scope.csv", summary)
print(summary)
for f in (OUT / "revised8/choice/prompts").glob("board*.json"):
    req = json.loads(read(f)[1]["content"])["requirement"]
    a = re.findall("[a-z0-9]+", req.lower())
    for t, c in read(ROOT / "qualify/requirements.json").items():
        b = re.findall("[a-z0-9]+", c["user_requirement"].lower())
        assert a != b
        prior.append(
            dict(
                task=t,
                board=f.stem,
                exact_text=0,
                token_similarity=round(difflib.SequenceMatcher(None, a, b, autojunk=False).ratio(), 5),
            )
        )
assert len(prior) == 300, len(prior)
write(dest / "board_check.csv", sorted(prior, key=lambda x: (x["task"], x["board"])))
