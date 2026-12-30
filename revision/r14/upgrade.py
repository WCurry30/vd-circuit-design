"""Two optional prompt changes. No evaluator, reference, task ID or result data."""

import re


def lowpass_template(topology, parent):
    text, rule = parent(topology)
    if topology != "sallen_key":
        return text, rule
    # Keep the source, buffer, decoupling and port conventions of the original expert.
    lines = text.splitlines()
    for old, new in [
        ("C1 N1 0 <calculate>", "C1 N1 OUT <calculate>"),
        ("C2 N2 OUT <calculate>", "C2 N2 0 <calculate>"),
    ]:
        if lines.count(old) != 1:
            raise ValueError("Unexpected upstream LPF template")
        lines[lines.index(old)] = new
    return "\n".join(lines), (
        "For a unity-gain Sallen-Key low-pass section C1 returns from the resistor junction to the buffer output, C2 shunts the positive input to ground. "
        "f0=1/(2*pi*sqrt(R1*R2*C1*C2)), Q=sqrt(R1*R2*C1*C2)/((R1+R2)*C2). "
        "For a second-order Butterworth response Q=1/sqrt(2) and fc=f0. Check both frequency and damping"
    )


def loop_notes(rows, request):
    """Check DC paths for a single linear voltage op amp, ignoring capacitors at DC."""
    if not re.search(r"(?i)amplif|preamp|linear|low[ -]pass|filter|buffer", request) or re.search(
        r"(?i)comparat|schmitt|oscillat|hyster|positive feedback|integrator|latch|open[ -]loop|relaxation|multivibrator",
        request,
    ):
        return {}
    if any(not r or r[0][0] not in "VRCX" or len(r) < 4 for r in rows):
        return {}
    amps = [r for r in rows if r[0][0] == "X"]
    if len(amps) != 1 or len(amps[0]) != 7 or amps[0][-1] != "LM2904":
        return {}
    ref, ip, im, hi, lo, out, _ = amps[0]
    fixed = {"0"}
    graph = {}
    caps = set()
    for row in rows:
        a, b = row[1:3]
        if row[0][0] == "V":
            if "0" not in (a, b):
                return {}
            fixed.update((a, b))
        elif row[0][0] == "R":
            graph.setdefault(a, set()).add(b)
            graph.setdefault(b, set()).add(a)
        elif row[0][0] == "C":
            caps.update((a, b))

    def path(start):
        seen = set()
        pending = [start]
        while pending:
            n = pending.pop()
            if n in seen:
                continue
            seen.add(n)
            if n not in fixed:
                pending.extend(graph.get(n, ()))
        return seen

    notes = {}
    if out in (hi, lo) or hi == lo:
        notes["rail_short"] = (
            f"{ref}: supply pins ({hi},{lo}) and output {out} must be distinct in a linear stage."
        )
    if im in fixed:
        notes["clamp"] = (
            f"{ref}: negative input {im} is fixed by a source or ground. A feedback divider needs a separate junction, free to move with the output."
        )
    elif im not in path(out):
        notes["open_loop"] = (
            f"{ref}: output {out} has no DC resistive path to negative input {im}. Check which input receives feedback; capacitors are open at DC."
        )
    if ip not in fixed and ip in path(out) and im == out:
        notes["positive"] = (
            f"{ref}: output {out} is shorted to the negative input (a follower), while a resistive path returns to the positive input {ip}. For closed-loop voltage gain separate the signal and divider nodes and return the divider to the negative pin."
        )
    if ip in caps and not path(ip).intersection(fixed | {out}):
        notes["isolated"] = (
            f"{ref}: input {ip} lacks a DC bias return. Check bias after any AC coupling, using a reference inside the common-mode range."
        )
    if im != out and im not in fixed and out in path(im) and len(graph.get(im, ())) == 1 and im not in caps:
        notes["stub"] = (
            f"{ref}: negative pin {im} has only one resistive neighbor. With negligible input current this branch has almost no drop. Check the return leg if gain differs from unity."
        )
    return notes
