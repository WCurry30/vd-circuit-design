"""Development replay only. Keep the two frozen evaluation partitions intact."""

import re, sys
from r2_common import read, table, statements
from r5_rules import R5, Catalog, dc_feedback


def token(x):
    v = str(x or "").upper().strip()
    # Consume a single delimiter, never consume the minus sign in power_-VCC.
    v = re.sub(r"^POWER(?:[_ -]SYMBOL)?[:_ ]", "", v)
    return {
        "GROUND": "GND",
        "V+": "VCC",
        "V-": "VEE",
        "+VCC": "VCC",
        "-VEE": "VEE",
        "+VDD": "VDD",
        "0": "GND",
        "0V": "GND",
    }.get(v, v)


class GuardedCatalog(Catalog):
    def lookup(self, c):
        q = c["search_query"].strip()
        p = c.get("parameters") or {}
        if not isinstance(p, dict):
            return None
        if re.fullmatch(r"(?i)(?:AC|DC)[ _-]voltage[ _-]source", q):
            return None
        if re.match(r"(?i)^connector_\d{2}x\d{2}", q):
            q = "Conn_" + q.split("_", 1)[-1]
            c = dict(c, search_query=q)
            if not self.exact(q):
                return None
        if not re.fullmatch(
            r"(?i)(?:power(?:[ _-]symbol)?(?:[:_ ].*)?|[+-]?(?:VCC|VEE|VDD|VSS|GND|GROUND)|V[+-]|[+-]?\d+(?:\.\d+)?V)",
            q,
        ) or re.search("connector", q, re.I):
            return super().lookup(c)
        fields = [
            q,
            c.get("uid"),
            p.get("net_name"),
            p.get("symbol"),
            p.get("net"),
            p.get("value"),
            p.get("voltage"),
        ]
        names = [token(s) for s in fields if s]
        if any(x in ["-VCC", "-VDD", "+VEE", "+GND", "-GND", "+VSS", "-VSS"] for x in names):
            return None
        rails = {x for x in names if x in ("VCC", "VEE", "VDD", "VSS", "GND")}
        volts = {float(x[:-1]) for x in names if re.fullmatch(r"[+-]?\d+(?:\.\d+)?V", x)}
        if len(rails) > 1 or len(volts) > 1:
            return None
        if volts:
            v = volts.pop()
            if not v or (rails and not rails.issubset({"VCC", "VDD"} if v > 0 else {"VEE", "VSS"})):
                return None
            name = f"{v:+g}V"
        elif rails:
            name = rails.pop()
        else:
            return super().lookup(c)
        for key in ["net_name", "symbol", "net"]:
            val = token(p.get(key))
            if (
                val
                and val != name
                and val not in ("VCC", "VEE", "VDD", "VSS", "GND")
                and not re.fullmatch(r"[+-]?\d+(?:\.\d+)?V", val)
            ):
                return None
        if any(str(p.get(k, "1")) != "1" for k in ("pins", "pin_count", "number_of_pins")):
            return None
        hit = self.exact(name)
        return hit if hit and hit["source_library"] == "power.kicad_sym" else None


def diagnostics(text):
    rows = statements(text)
    messages = []
    pairs = {}
    for d in rows:
        if d[0][0] == "V" and len(d) >= 4:
            key = tuple(sorted(d[1:3]))
            pairs.setdefault(key, []).append(d[0])
    for nodes, refs in pairs.items():
        if len(refs) > 1:
            messages.append(
                "Ideal voltage sources in parallel: "
                + ", ".join(refs)
                + " on "
                + str(nodes)
                + ". Check duplicate supply or measurement sources."
            )
    for amp in rows:
        if amp[0][0] != "X" or len(amp) != 7 or amp[-1] != "LM2904":
            continue
        for node in amp[1:3]:
            if node == "0":
                continue
            paths = [d[0][0] for d in rows if d is not amp and node in d[1:-1]]
            if paths and set(paths) == {"C"}:
                messages.append(
                    f"{amp[0]} input {node} has only capacitive connections. Check its DC bias return path."
                )
    hint = dc_feedback(text)
    if hint:
        messages.append(hint)
    return messages


def run():
    root = R5 / sys.argv[1]
    root.mkdir()
    src = R5 / "continued/medium"
    cat = GuardedCatalog()
    changes = []
    notes = []
    for query, p, expected in [
        ("power_-VCC", {}, None),
        ("power symbol", {"symbol": "power_-VCC"}, None),
        ("Power_Symbol:+15V", {"net_name": "-15V"}, None),
        ("Power_Symbol:-12V", {}, "-12V"),
        ("Power_Symbol:GND", {}, "GND"),
        ("Power_Symbol_GND", {"net_name": "VCC"}, None),
        ("Power_Symbol", {"net_name": "V-"}, "VEE"),
        ("DC Voltage Source", {}, None),
        ("Connector_02x01_Pin", {"pin_count": 2}, None),
        ("pin header", {}, None),
    ]:
        got = cat.lookup(dict(search_query=query, parameters=p))
        assert (got or {}).get("lib_id") == expected, (query, expected)
    for f in sorted(src.glob("*/*/plan.json")):
        t = f.parent.parent.name
        arm = f.parent.name
        if arm not in ("full", "pure"):
            continue
        old = read(f.parent / "retrieved.json")
        for item in read(f)["components"]:
            uid = item["uid"]
            before = (old[uid] or {}).get("lib_id")
            after = (cat.lookup(item) or {}).get("lib_id")
            if before != after:
                changes.append(
                    dict(
                        task=t, arm=arm, uid=uid, query=item["search_query"], before=before, after=after
                    )
                )
    for f in sorted(src.glob("*/*/attempt_*/normalization.json")):
        text = read(f)["normalized"]
        msg = diagnostics(text)
        old = read(f.parent / "score.json")
        if msg:
            notes.append(dict(path=str(f.relative_to(src)), passed=old["passed"], message=" ".join(msg)))
    table(root / "lookup.csv", changes)
    table(root / "feedback.csv", notes)
    print("changes", len(changes), "notices", len(notes))
    assert all(
        any(x in n["path"] for n in notes) for x in ["eda_006/full/attempt_3", "eda_202/full/attempt_3"]
    )


if __name__ == "__main__":
    run()
