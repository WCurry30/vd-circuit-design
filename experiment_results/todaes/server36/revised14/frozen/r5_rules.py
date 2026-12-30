"""Common catalog guard, DC diagnostics, and auditable schematic-core acceptance."""

import re
from r3_symbols import SignedCatalog, deliver
from r2_common import OUT, statements, read
from revised_delivery import project, metrics

R5 = OUT / "revised5"
CLARIFY = "Specify connector pin_count or exact symbol. Count electrical contacts, excluding mounting pins. If the requirement leaves this open, state the count you choose for the design. Do not assume one pin."
CONNECTOR = re.compile(r"conn(?:ector)?|header|terminal|jst", re.I)


def count_status(c):
    q = c["search_query"]
    params = c.get("parameters") or {}
    if not CONNECTOR.search(q) or not isinstance(params, dict):
        return None, None
    counts = set()
    for x in (q, params.get("symbol"), params.get("type"), params.get("package")):
        v = str(x or "")
        for a, b in re.findall(r"(?<!\d)(\d{1,2})\s*[xX×]\s*(\d{1,2})(?!\d)", v):
            counts.add(int(a) * int(b))
        for a in re.findall(r"(?i)(?<!\d)(\d{1,2})[ _-]*(?:pins?|contacts?|positions?)(?![a-z])", v):
            counts.add(int(a))
        m = re.fullmatch(r"(?i)(?:screw_terminal|connector|header)_(\d{1,2})", v)
        if m:
            counts.add(int(m[1]))
    for k in ("pins", "pin_count", "number_of_pins"):
        if k in params and params[k] is not None:
            if not re.fullmatch(r"\d{1,2}", str(params[k])):
                return None, "invalid_count"
            counts.add(int(params[k]))
    if not counts:
        return None, "missing_count"
    if len(counts) != 1 or not 1 <= min(counts) <= 99:
        return None, "conflicting_count"
    return counts.pop(), None


def power_alias(text):
    x = str(text or "").strip().upper().removeprefix("POWER:")
    m = re.fullmatch(
        r"(?:POWER[ _-]+)?(?:SYMBOL[ _-]+)?([+-]?(?:VCC|VEE|VDD|VSS|GND|GROUND))(?:[ _-]+SYMBOL)?", x
    )
    if m:
        return "GND" if m[1] == "GROUND" else m[1]
    return text


class Catalog(SignedCatalog):
    def lookup(self, c):
        q = c["search_query"].strip()
        p = c.get("parameters") or {}
        if not isinstance(p, dict):
            return None
        n, error = count_status(c)
        if error:
            if error != "missing_count" or not re.fullmatch(r"[A-Za-z0-9_.+-]+", q) or not self.exact(q):
                return None
        if n:
            p = dict(p, pin_count=n)
            if re.fullmatch(r"(?i)(?:pin[ _-]*)?(?:header|connector)(?:[ _-]generic)?", q) and not p.get(
                "symbol"
            ):
                q = f"Conn_01x{n:02}"
        if re.fullmatch(r"(?i)(?:transistor_bjt:)?2n2222a?(?:[_ -].*)?", q):
            # The physical library lacks this exact device. Never substitute an unrelated hit.
            if q.upper() == "2N2222":
                v = self.exact("Q_NPN_EBC")
                return dict(v, role_only=True, requested_model="2N2222") if v and n is None else None
            return self.exact(q)
        p = {
            k: power_alias(v) if k in ("symbol", "net", "net_name", "value") else v for k, v in p.items()
        }
        q = power_alias(q)
        if re.match(r"(?i)^power[ _-]symbol[ _-]", q):
            return None
        return super().lookup(dict(c, search_query=q, parameters=p))


def dc_feedback(text):
    try:
        devs = statements(text)
    except ValueError:
        return ""
    # A capacitor is open at DC. Only diagnose purely capacitive or isolated passive output islands.
    seen = {"OUT"}
    for _ in range(len(devs)):
        old = len(seen)
        for row in devs:
            if row[0][0] in "RLV" and seen.intersection(row[1:3]):
                seen.update(row[1:3])
        if len(seen) == old:
            break
    if "0" in seen:
        return ""
    cap = False
    for r in devs:
        k = r[0][0]
        size = {"X": 5, "M": 4, "Q": 3}.get(k, 2)
        if not seen.intersection(r[1 : size + 1]):
            continue
        if k == "C":
            cap = True
        elif k not in "RLVI":
            return ""
    if cap:
        return "OUT lacks a DC return path. Coupling capacitors are open at DC. Check the output network and provide a compatible DC reference while preserving the required load and signal path."
    return ""


def assess(folder, work, case, catalog, target):
    text = read(work / "normalization.json")["normalized"]
    result = dict(
        binding="not_provided", core=False, delivery=None, issues=[], mapping=[], before=[], after=[]
    )
    if not (folder / "bindings.json").exists():
        return result
    parts = read(folder / "retrieved.json")
    links = read(folder / "bindings.json")
    result.update(binding="blocked", delivery=False)
    try:
        spec, _ = project(text, parts, links)
    except (ValueError, IndexError) as exc:
        result["issues"].append(str(exc)[:160])
        return result
    result.update(mapping=spec["mappings"], issues=spec["issues"])
    if spec["issues"]:
        return result
    result["binding"] = (
        "symbol_only" if any(x.get("symbol_only") for x in spec["mappings"]) else "consistent"
    )
    if not read(work / "score.json")["passed"]:
        return result
    before = metrics(work / "evaluation")
    result["before"] = before
    try:
        after = deliver(text, parts, links, case, target, catalog)
    except (ValueError, KeyError) as e:
        result["issues"].append(str(e)[:240])
        return result
    result["after"] = after
    result["core"] = (
        bool(before)
        and len(before) == len(after)
        and all(abs(x - y) < 1e-6 for x, y in zip(before, after))
    )
    result["delivery"] = result["core"] and result["binding"] == "consistent"
    return result
