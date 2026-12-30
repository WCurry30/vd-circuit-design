"""Common port canonicalization and explicit supply handling for the isolated R8 evaluation."""

import re
from revised_policy import statements
from shared_spice_evaluator import _spice_number

WIDTH = {"Q": 3, "M": 4, "X": 5, "V": 2, "I": 2, "D": 2, "C": 2, "R": 2, "L": 2}


def port(text, case):
    # A DC fixture may have one unambiguous positive numeric source node. Never merge nets.
    if case["checks"][0]["nodes"]["input"] != "VCC" or re.search(
        r"(?im)^\s*(?:\+|\.subckt|\.param|\.model)|[{}()]",
        "\n".join(x for x in text.splitlines() if not x.strip().startswith("*")),
    ):
        return text, {}
    try:
        devices = statements(text)
        supply = [d for d in devices if d[0][0] == "V" and d[2] == "0"]
        if len(supply) != 1:
            return text, {}
        d = supply[0]
        node = d[1]
        if (
            not re.fullmatch("[1-9][0-9]*", node)
            or len(d) not in (4, 5)
            or (len(d) == 5 and d[3] != "DC")
            or not _spice_number(d[-1]) > 0
        ):
            return text, {}
        changed = []
        hits = 0
        for d in devices:
            n = WIDTH[d[0][0]]
            if len(d) < n + 2 or "VCC" in d[1 : n + 1]:
                return text, {}
            hits += d[1 : n + 1].count(node)
            changed.append([d[0], *["VCC" if s == node else s for s in d[1 : n + 1]], *d[n + 1 :]])
        if hits < 2:
            return text, {}
        lines = []
        for line in text.splitlines(keepends=True):
            pieces = re.split(r"(\s+)", line.lstrip())
            kind = pieces[0][:1].upper()
            if kind in WIDTH:
                for i in range(2, 2 * WIDTH[kind] + 1, 2):
                    if pieces[i] == node:
                        pieces[i] = "VCC"
                line = line[: len(line) - len(line.lstrip())] + "".join(pieces)
            lines.append(line)
        new = "".join(lines)
        if statements(new) != changed:
            return text, {}
        return new, {node: "VCC"}
    except (IndexError, KeyError, ValueError):
        return text, {}


def rail_plan(plan, requirement):
    from r7_physical import voltages

    proposed = voltages(plan)[0]
    dual = re.search(r"(?i)\bdual\s+([0-9.]+)\s*V\s+supplies", requirement)
    fixed = re.search(r"(?i)\b(\d+(?:\.\d+)?)\s*V\s+supply\b", requirement)
    sweep = re.search(
        r"(?i)both\s+([\d.]+)\s*V\s+and\s+([\d.]+)\s*V\s+(?:input\s+)?supplies", requirement
    )
    source = "plan"
    rails = proposed
    if dual:
        rails = [-float(dual[1]), float(dual[1])]
        source = "requirement"
    elif sweep:
        rails = [float(sweep[1]), float(sweep[2])]
        source = "sweep"
    elif fixed:
        rails = [float(fixed[1])]
        source = "requirement"
    elif re.search(r"(?i)single[- ]supply", requirement) and any(x < 0 for x in rails):
        rails = []
        source = "ambiguous"
    elif "dual supply" in requirement.lower() and not any(x < 0 for x in rails):
        rails = []
        source = "ambiguous"
    if source == "plan" and (len([x for x in rails if x > 0]) != 1 or len(rails) > 2):
        rails = []
        source = "ambiguous"
    return dict(source=source, rails=rails, planned=proposed)


def constrain(system, policy):
    levels = policy["rails"]
    source = policy["source"]
    if not levels or source == "sweep":
        return system
    pos = levels[-1]
    neg = levels[0] if len(levels) > 1 else 0
    if not 0 < pos <= 36 or not -36 <= neg <= 0:
        return system
    if "Required topology template:" in system and "VCC VCC 0 DC" in system:
        # Change only the supply statements and the LM2904 supply pin of the public template.
        old = re.search(r"(?m)^VCC VCC 0 DC [\d.]+(?:\nVEE VEE 0 DC -[\d.]+)?$", system)
        if old:
            replacement = f"VCC VCC 0 DC {pos:g}" + (f"\nVEE VEE 0 DC {neg:g}" if neg else "")
            system = system[: old.start()] + replacement + system[old.end() :]
            system = re.sub(
                r"(?m)^(X\S+ \S+ \S+ VCC) (?:0|VEE) (\S+ LM2904)$",
                r"\g<1> " + ("VEE" if neg else "0") + r" \g<2>",
                system,
            )
            if not neg:
                system = system.replace("\nCDECN VEE 0 100n", "")
            return system
    if source == "plan":
        system += (
            f"\nDeclared power rails in the selected parts: VCC {pos:g} V"
            + (f", VEE {neg:g} V" if neg else "")
            + ". Respect the public requirement first. Keep the source and device supply pins consistent with the declaration."
        )
    return system
