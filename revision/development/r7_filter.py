"""Select filter topology from the original request, independently of planner text and example devices."""

import re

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
