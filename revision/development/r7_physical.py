import re
def voltages(plan):
    explicit = set()
    labels = []
    for c in plan["components"]:
        q = c["search_query"]
        p = c.get("parameters") or {}
        if not re.search(r"power|vcc|vee|vdd|[+-]\d+V", q, re.I):
            continue
        fields = [q] + [str(p[k]) for k in ["net_name", "symbol", "voltage"] if p.get(k)]
        labels.append(" ".join(fields))
        for s in fields:
            for v in s.split("_or_"):
                m = re.fullmatch(r"(?:power(?:symbol)?:)?([+-]?\d+(?:\.\d+)?)V", v.strip(), re.I)
                if m:
                    explicit.add(float(m[1]))
    # The SPICE reference node is present independently of supply sources.
    explicit.discard(0.0)
    return sorted(explicit), labels


