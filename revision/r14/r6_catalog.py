"""Same catalog guard for both planners."""

import re

from r5_rules import Catalog, CONNECTOR, count_status


def token(x):
    v = str(x or "").upper().strip()
    # Consume a single delimiter, never consume the minus sign in power_-VCC.
    v = re.sub(r"^POWER(?:[_ -]?SYMBOL)?[:_ ]", "", v)
    tagged = re.fullmatch(r"(VCC|VDD|VEE|VSS)_([+-]?)([0-9]+(?:\.[0-9]+)?V)", v)
    if tagged:
        sign = "+" if tagged[1] in ("VCC", "VDD") else "-"
        if tagged[2] and sign != tagged[2]:
            return "SIGN_CONFLICT"
        return sign + tagged[3]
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
        # The model contract names the simulator NPN. Its symbol certifies roles only.
        if re.fullmatch(
            r"(?i)(?:transistor_bjt:)?(?:2N2222(?:[ _-]+(?:NPN(?:[ _-]+(?:transistor|BJT))?|BJT|transistor))?|(?:NPN[ _-]+)?(?:transistor|BJT)[ _-]+2N2222)",
            q,
        ):
            if any(str(p[k]) != "3" for k in ("pin_count", "pins", "number_of_pins") if k in p):
                return None
            symbol = str(p.get("symbol") or "Q_NPN_EBC").split(":")[-1].upper()
            if symbol == "2N2222":
                symbol = "Q_NPN_EBC"
            if not re.fullmatch("Q_NPN_[BCE]{3}", symbol) or set(symbol[-3:]) != set("BCE"):
                return None
            part = self.exact(symbol)
            if not part or len({str(pin["num"]) for pin in part["pins"]}) != 3:
                return None
            return dict(part, role_only=True, requested_model="2N2222")
        if CONNECTOR.search(q):
            _, error = count_status(c)
            if error and (error != "missing_count" or not self.exact(q.split(":")[-1])):
                return None
            symbol = str(p.get("symbol") or "").split(":")[-1]
            if symbol and re.fullmatch(r"(?i)Conn_\d+x\d+.*", symbol):
                if not self.exact(symbol):
                    return None
                if re.fullmatch(r"(?i)Conn_\d+x\d+.*", q.split(":")[-1]) and symbol != q.split(":")[-1]:
                    return None
                c = dict(c, search_query=symbol)
                q = symbol
        if re.fullmatch(r"(?i)(?:AC|DC)[ _-]voltage[ _-]source", q):
            return None
        if re.match(r"(?i)^connector_\d{2}x\d{2}", q):
            q = "Conn_" + q.split("_", 1)[-1]
            c = dict(c, search_query=q)
            if not self.exact(q):
                return None
        if not re.fullmatch(
            r"(?i)(?:power(?:[ _-]?symbol)?(?:[:_ ].*)?|[+-]?(?:VCC|VEE|VDD|VSS|GND|GROUND)|V[+-]|[+-]?\d+(?:\.\d+)?V)",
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
        names = [token(s) for s in fields if s is not None]
        if "SIGN_CONFLICT" in names:
            return None
        for key in ("voltage", "value"):
            raw = str(p.get(key, "")).replace(" ", "").upper()
            if re.fullmatch(r"[+-]?\d+(?:\.\d+)?V?", raw):
                names.append(token(raw.rstrip("V") + "V"))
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
