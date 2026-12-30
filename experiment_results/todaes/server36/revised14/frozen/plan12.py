"""Two candidates, unchanged semantic score. Prefer feasible BOMs only with coverage preserved."""

from collections import Counter
import re
from r3_paired import normalize_plan
from r9_catalog import role
from r5_rules import count_status
from r8_rules import rail_plan
import pure_binding, r3_paired


def empty(x):
    return isinstance(x, dict) and type(x.get("quantity")) in (str, int) and str(x["quantity"]) == "0"


def active(data):
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("components"), list)
        or not any(map(empty, data["components"]))
    ):
        return data
    omit = [x for x in data["components"] if empty(x)]
    retain = [x for x in data["components"] if not empty(x)]
    normalize_plan(
        dict(data, components=[dict(x, quantity=1) if empty(x) else x for x in data["components"]])
    )
    if not all(
        isinstance(x.get("search_query"), str)
        and x["search_query"].strip()
        and re.fullmatch("[A-Za-z][A-Za-z0-9_]*", str(x.get("uid") or ""))
        for x in data["components"]
    ):
        raise ValueError("ambiguous identifiers")
    keys = {x["uid"].casefold() for x in data["components"]}
    if len(keys) != len(data["components"]):
        raise ValueError("ambiguous identifiers")
    return dict(data, components=retain, noninstalled=omit)


def adapt(data):
    return normalize_plan(active(data))


def install():
    r3_paired.normalize_plan = pure_binding.normalize_plan = adapt


def evaluate(plan, catalog, req):
    parts = catalog.parts(plan)
    coverage = Counter()
    gaps = []
    rails = set()
    needs_supply = False
    for c in plan["components"]:
        v = parts[c["uid"]]
        q = c["search_query"]
        label = role(c)
        if v and v["source_library"] == "power.kicad_sym":
            rails.add(v["lib_id"])
            continue
        if label == "net_label" or re.fullmatch(r"(?i)ac[ _-]voltage[ _-]source", q):
            continue
        if label == "external_source" or re.fullmatch(r"(?i)power[ _-]?symbol", q):
            if not v:
                needs_supply = True
            continue
        # In KiCad's RxC_Pin convention, Pin is a suffix, not the column count.
        # This signature only compares roles. It never changes the actual library query.
        grid = re.sub(r"(?i)(\d{1,2}[x×]\d{1,2})_pin$", r"\1", q)
        n, err = count_status(dict(c, search_query=grid))
        if n and not err:
            key = f"connector:{n}"
        elif v:
            key = v.get("requested_model") or v["lib_id"]
        else:
            key = q.split(":")[-1]
        coverage[key.casefold()] += 1
        if v is None:
            gaps.append("missing:" + q)
    constraint = rail_plan(plan, req)
    explicit = constraint["source"] == "requirement"
    requested = set(constraint["rails"]) if explicit else set()
    proposed = set(constraint["planned"])
    if explicit and proposed - requested:
        gaps.append("supply conflict")
    power = bool(rails - {"GND"})
    if needs_supply and not power:
        gaps.append("source without supply symbol")
    return dict(
        coverage=dict(coverage),
        gaps=gaps,
        power=power,
        explicit=explicit,
        levels=sorted(proposed),
        requested=sorted(requested),
    )


def dominates(a, b):
    if a["gaps"] or not b["gaps"]:
        return False
    if "source without supply symbol" in b["gaps"] and not a["power"]:
        return False
    if b["power"] and not a["power"]:
        return False
    if b["explicit"] and b["requested"] and a["levels"] != b["requested"]:
        return False
    return Counter(a["coverage"]) >= Counter(b["coverage"])


def choose(valid, catalog, req):
    if not valid:
        return None, dict(reason="no valid plan")
    ranked = sorted(valid, key=lambda c: c["score"], reverse=True)
    reports = [evaluate(c["plan"], catalog, req) for c in ranked]
    chosen = next((i for i, x in enumerate(reports[1:], 1) if dominates(x, reports[0])), 0)
    return ranked[chosen], dict(
        old=ranked[0]["index"],
        new=ranked[chosen]["index"],
        reports=reports,
        reason="coverage and feasibility" if chosen else "semantic score",
    )
