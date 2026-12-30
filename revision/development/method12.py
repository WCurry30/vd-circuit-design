"""Install the candidate in a new Python process before starting any new batch. No experiment selection."""

from r7_filter import RequestFilter
from budget_replay import EXPERTS
from r2_common import read, save
import r6_run
from upgrade import lowpass_template
from repair import update
from plan12 import install as apply_quantity


class Filter(RequestFilter):
    @staticmethod
    def _template(topology):
        return lowpass_template(topology, RequestFilter._template)


original_advice = r6_run.advice


def guidance(folder, case, n):
    s = original_advice(folder, case, n)
    old = folder / f"attempt_{n - 1}/normalization.json"
    if not old.exists():
        return s
    dest = folder / f"generation_{n}"
    fn = dest / "diagnostics.json"
    notes = read(fn) if fn.exists() else {}
    revised, ev = update(read(old)["normalized"], case["user_requirement"], case["targets"], notes, False)
    if notes == revised:
        return s

    def form(d):
        return "\nRepair diagnostics for the last failed circuit:\n" + "\n".join(d.values()) if d else ""

    assert s == form(notes)
    if fn.exists():
        fn.rename(dest / "prior_diagnostics.json")
    save(fn, revised)
    save(dest / "action.json", dict(**ev, before=s, after=form(revised)))
    return form(revised)


def install():
    apply_quantity()
    EXPERTS["filter"] = Filter
    r6_run.advice = guidance
