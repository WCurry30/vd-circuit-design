"""Select filter topology from the original request, independently of planner text and example devices."""

import re
from r7_run import R7, SRC, CASES, read, save
from r2_common import table
from runtime_experts.filter_expert import FilterExpert


class RequestFilter(FilterExpert):
    @staticmethod
    def _topology(requirement):
        s = (
            requirement.removeprefix("Original user requirement:\n")
            .split("\nShared public interface:")[0]
            .split("\n\nPlanner elaboration:")[0]
            .strip()
            .lower()
        )
        if re.search(r"sallen[ -]?key", s):
            return "sallen_key"
        if "buffer" in s and re.search(
            r"\b(?:two|multiple|sequential|cascaded|each|stages|sections|[2-9])\b", s
        ):
            if re.search(r"\b(?:sequential|cascaded|each|stages|sections)\b", s):
                return "cascaded_buffered_rc"
        if "buffer" in s and "op-amp" in s:
            return "buffered_rc"
        return FilterExpert._topology(s)

    def get_netlist_prompts(self, elaborated_req, uid_hint, iteration, previous_spice, feedback):
        topology = self._topology(elaborated_req)
        if topology == "cascaded_buffered_rc":
            system = f"You generate SPICE netlists for low-pass filters.\nVisible component hints: {uid_hint}\nSelected topology from the visible requirement: {topology}\nUse the requested number of buffered sections, and check the overall cutoff. Follow the public topology and source contract. Return the complete SPICE circuit only."
            user = f"Design requirement:\n{elaborated_req}\n"
            if iteration > 1:
                user += f"Previous SPICE:\n```spice\n{previous_spice}\n```\nSimulator feedback:\n{feedback}\n"
        else:
            system, user = super().get_netlist_prompts(
                elaborated_req, uid_hint, iteration, previous_spice, feedback
            )
            user = user.replace(
                "Change component values only; keep the required topology unchanged.\n", ""
            )
        if iteration > 1:
            user += "Repair wiring and port errors before tuning component values. Preserve the requested topology.\n"
        return system, user


def verify():
    checks = []
    labels = {
        "buffered_rc": "buffered_rc",
        "two_buffered_rc": "cascaded_buffered_rc",
        "passive_rc": "passive_rc",
        "sallen_key": "sallen_key",
        "active_rc": "inverting_active",
    }
    for t, case in CASES.items():
        q = case["user_requirement"]
        if "filter" not in q.lower():
            continue
        new = RequestFilter._topology(q)
        assert new == labels.get(case["topology"], case["topology"]), (t, new, case["topology"])
        for a in ["pure", "full"]:
            f = SRC / t / a / "plan.json"
            text = read(f)["elaborated_requirement"] if f.exists() else q
            if not f.exists() and a == "pure":
                continue
            expected = RequestFilter._topology(text)
            assert expected == new
            expert = RequestFilter()
            system, user = expert.get_netlist_prompts(text, "", 2, "* prior", "check connections")
            assert "Change component values only" not in user and "check connections" in user
            checks.append(
                dict(
                    t=t,
                    source=a if f.exists() else "original only",
                    before=FilterExpert._topology(text),
                    after=new,
                )
            )
    table(R7 / "routing.csv", checks)
    save(
        R7 / "replication.json",
        dict(
            selected=read(R7 / "decision.json")["selected"],
            change="Both arms use RequestFilter for repeats. Use only original user text for template routing. Retain shared synthesis, scoring, source definitions, and early stopping. Prior fixed-message ablation retains old routing.",
            caps=[104, 104],
        ),
    )
    print(checks)


if __name__ == "__main__":
    verify()
