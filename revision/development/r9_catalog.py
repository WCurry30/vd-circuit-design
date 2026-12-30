"""Shared query normalization; preserve device/fixture and generic-symbol distinctions."""

import re
from r6_catalog import GuardedCatalog, token
from r5_rules import count_status


def role(c):
    q = c["search_query"].strip().lower().replace("_", " ")
    if q in ("net label", "netlabel"):
        return "net_label"
    if q in ("ac voltage source", "dc voltage source", "dc power source", "dc power supply"):
        return "external_source"
    return "library"


class Catalog(GuardedCatalog):
    def lookup(self, c):
        q = c["search_query"].strip()
        p = c.get("parameters") or {}
        if not isinstance(p, dict):
            return None
        symbol = str(p.get("symbol") or "").strip()
        if q.casefold() == "supply":
            if not any(
                re.fullmatch(r"(?:VCC|VEE|VDD|VSS|GND|[+-]?\d+(?:\.\d+)?V)", token(p.get(x)))
                for x in ("net", "net_name", "symbol")
            ):
                return None
            if re.search("dual|bipolar", str(p.get("type", "")), re.I):
                return None
            return super().lookup(dict(c, search_query="Power_Symbol"))
        if re.fullmatch(r"(?i)(?:input|output|signal|power|led)[ _-]connector", q):
            n, error = count_status(c)
            if (
                not symbol
                and not error
                and n
                and not any(p.get(x) for x in ("package", "type", "footprint"))
            ):
                return super().lookup(dict(c, search_query="connector"))
        if re.fullmatch(r"(?i)(?:Connector_Coaxial:BNC|BNC(?: connector)?)", q):
            n, error = count_status(c)
            if symbol:
                return super().lookup(c)
            if n != 2 or error or any(p.get(x) for x in ("package", "footprint", "type")):
                return None
            v = self.exact("Conn_Coaxial")
            if not v or {str(pin["num"]) for pin in v["pins"]} != {"1", "2"}:
                return None
            return dict(v, role_only=True, requested_model="BNC")
        return super().lookup(c)
