"""R3 shared lookup and serialized pin-to-net contract for KiCad delivery."""

import re
import uuid

from library_dimensions import dimension
from r2_common import OUT, SharedCatalog, read, save
from r2_structured import connector_query
from revised_catalog import bindings_for as original_bindings
from revised_delivery import SchematicGenerator, evaluate_text, export, metrics, project

R3 = OUT / "revised3"
RAILS = {"GND", "VCC", "VEE", "VDD", "VSS"}


def rail(s):
    q = re.sub(r"[ _-]+", " ", str(s).strip().upper().removeprefix("POWER:"))
    if q in ("GROUND", "GROUND SYMBOL", "GND SYMBOL", "0"):
        return "GND"
    return q if q in RAILS else None


def query(c):
    q = c["search_query"].strip()
    p = c.get("parameters") or {}
    if not isinstance(p, dict):
        return None
    if rail(q) or re.fullmatch(r"(?:dc[ _-])?power(?:[ _-](?:symbol|supply|source))?", q, re.I):
        names = {rail(x) for x in (q, c.get("uid"), p.get("symbol"), p.get("net"), p.get("value"))} - {
            None
        }
        if len(names) != 1:
            return None
        name = names.pop()
        value = str(p.get("value", "")).strip()
        if value.startswith("-") and name in ("VCC", "VDD", "GND"):
            return None
        if value.startswith("+") and name in ("VEE", "GND"):
            return None
        return name
    if q.startswith("Connector_Generic:"):
        q = q.rsplit(":", 1)[-1]
    if re.search(r"conn|header|terminal|jst", q, re.I):
        counts = set()
        for field in (q, p.get("type"), p.get("symbol"), p.get("package")):
            field = str(field or "")
            grid = re.search(r"(?<!\d)(\d{1,2})\s*[xX×]\s*(\d{1,2})(?!\d)", field)
            number = re.fullmatch(r"(?i)(?:screw_terminal|connector|header)_(\d{1,2})", field)
            if grid:
                counts.add(int(grid[1]) * int(grid[2]))
            if number:
                counts.add(int(number[1]))
        for k in ("pins", "number_of_pins", "pin_count"):
            if str(p.get(k, "")).isdigit():
                counts.add(int(p[k]))
        if len(counts) > 1:
            return None
        if counts:
            n = counts.pop()
            if n < 1 or n > 99:
                return None
            p = dict(p, pin_count=n)
            if (
                re.fullmatch("(?i)connector", q)
                and not p.get("symbol")
                and re.fullmatch(r"(?i)screw_terminal_\d+", str(p.get("type")))
            ):
                return f"Screw_Terminal_01x{n:02}"
        elif re.fullmatch(r"(?i)(?:connector|header)(?:[_ -]generic)?(?:[_ -][\d.]+mm)?", q):
            return None
    return connector_query(dict(c, search_query=q, parameters=p))


def bindings_for(components, parts):
    # Recognize the library's own explicit transistor role, even when the query is only a model ID.
    tagged = []
    for c in components:
        part = parts.get(c["uid"]) or {}
        if re.fullmatch(r"Q_NPN_[BCE]{3}", part.get("lib_id", "")):
            c = dict(c, search_query="NPN")
        tagged.append(c)
    rows = original_bindings(tagged, parts)
    for b in rows:
        v = parts.get(b["physical_uid"]) or {}
        if v.get("source_library") == "power.kicad_sym" or v.get("lib_id") in RAILS:
            b.update(spice_prefix=None, spice_reference=None)
    return rows


class Catalog(SharedCatalog):
    def lookup(self, c):
        q = query(c)
        if not q:
            return None
        v = self.exact(q) if q in RAILS else super().search(q)["data"]
        if not v:
            return None
        if v["source_library"] == "power.kicad_sym" and q != v["lib_id"]:
            return None
        if q in RAILS and (v["source_library"] != "power.kicad_sym" or v["lib_id"] != q):
            return None
        contacts = {str(x["num"]) for x in v["pins"] if not str(x["num"]).upper().startswith("MP")}
        p = c.get("parameters") or {}
        for key in ("pins", "pin_count", "number_of_pins"):
            n = str(p.get(key, ""))
            if n.isdigit() and int(n) != len(contacts):
                return None
        if dimension(q)[0] == "connector" and len(contacts) != dimension(q)[1]:
            return None
        return v

    def parts(self, plan):
        result = {}
        for c in plan["components"]:
            uid = c["uid"]
            v = self.lookup(c)
            if uid in result:
                raise ValueError("duplicate UID")
            result[uid] = (
                dict(
                    v,
                    uid=uid,
                    planned_value=(c.get("parameters") or {}).get("value", c.get("value", "")),
                )
                if v
                else None
            )
        return result


SIGNED = {"+VCC": "VCC", "-VEE": "VEE", "+VDD": "VDD"}


class SignedCatalog(Catalog):
    def lookup(self, c):
        q = c["search_query"].strip()
        p = c.get("parameters") or {}

        if not isinstance(p, dict):
            return None

        def short(s):
            return str(s or "").strip().upper().removeprefix("POWER:")

        def normalize(s):
            return SIGNED.get(short(s), rail(s))

        generic = re.fullmatch(r"(?i)(?:dc[ _-])?power(?:[ _-](?:supply|source|symbol))?", q)
        if not (normalize(q) or generic):
            if re.fullmatch(r"[+-](?:VCC|VEE|VDD|VSS|GND)", short(q)):
                return None
            return super().lookup(c)
        fields = [q, c.get("uid"), p.get("symbol"), p.get("net_name"), p.get("net"), p.get("value")]
        if any(short(x) in ("-VCC", "+VEE", "-VDD", "+GND", "-GND") for x in fields):
            return None
        names = {normalize(x) for x in fields} - {None}
        if len(names) != 1:
            return None
        name = names.pop()
        if any(v and normalize(v) != name for v in (p.get("net"), p.get("net_name"), p.get("symbol"))):
            return None
        return super().lookup(dict(c, search_query=name))


def validate(spec, symbols):
    nets = spec["nets"]
    used = set()
    for mapping in spec["mappings"]:
        for pin, name in mapping["connections"].items():
            if nets.get(pin) != name:
                raise ValueError("missing or changed pin " + pin)
            used.add(pin)
    if used != set(nets):
        raise ValueError("extra pin")
    for ref, pp, value in spec["devices"]:
        if value == "LM2904" and (nets[pp[0]] == nets[pp[1]] or nets[pp[2]] == nets[pp[3]]):
            raise ValueError("shorted inputs or supplies")
    for net, lib in spec["power"].items():
        if net not in nets.values() or rail(net) != lib or symbols[lib]["lib_id"] != lib:
            raise ValueError("rail mismatch")


def draw(spec, symbols, sch):
    if spec["issues"]:
        raise ValueError("unresolved device")
    validate(spec, symbols)
    libs = {}
    body = []
    sheet = uuid.uuid4()
    slot = 0
    for ref, pp, value in spec["devices"]:
        uid = pp[0].split(":")[0]
        info = symbols[uid]
        lib = info["lib_id"]
        raw = info["raw_symbol_definition"]
        embedded = raw.replace(f'(symbol "{lib}"', f'(symbol "Project_Lib:{lib}"', 1)
        if embedded == raw or libs.setdefault(lib, embedded) != embedded:
            raise ValueError("symbol conflict")
        xy = SchematicGenerator()._parse_pins_from_sexpr(raw)
        second = lib == "LM2904" and pp[0].endswith(":5")
        for unit in [2] if second else [1, 3] if lib == "LM2904" else [1]:
            x = 34.29 + 48.26 * (slot % 5)
            y = 31.75 + 44.45 * (slot // 5)
            slot += 1
            if y > 180:
                raise ValueError("page full")
            body.append(f'''(symbol (lib_id "Project_Lib:{lib}") (at {x:.3f} {y:.3f} 0) (unit {unit}) (uuid {uuid.uuid4()})
              (property "Reference" "{uid}" (at {x:.3f} {y - 12.7:.3f} 0) (effects (font (size 1.27 1.27))))
              (property "Value" "{value}" (at {x:.3f} {y + 12.7:.3f} 0) (effects (font (size 1.27 1.27))))
              (instances (project "design" (path "/{sheet}" (reference "{uid}") (unit {unit})))) )''')
            for p in pp:
                num = p.split(":")[1]
                if (lib == "LM2904" and num in ("8", "4")) != (unit == 3):
                    continue
                dx, dy = xy[num]
                angle = 180 if dx < 0 else 0
                net = spec["nets"][p]
                if net in spec["power"]:
                    name = spec["power"][net]
                    src = symbols[name]["raw_symbol_definition"]
                    libs[name] = src.replace(f'(symbol "{name}"', f'(symbol "Project_Lib:{name}"', 1)
                    ax, ay = x + dx, y - dy
                    pw = f"#PWR{len(body):04}"
                    body.append(f'''(symbol (lib_id "Project_Lib:{name}") (at {ax:.3f} {ay:.3f} 0) (unit 1) (uuid {uuid.uuid4()})
                      (property "Reference" "{pw}" (at {ax:.3f} {ay:.3f} 0) (effects (font (size 1 1)) hide))
                      (property "Value" "{name}" (at {ax:.3f} {ay + (-3.81 if name != "GND" else 3.81):.3f} 0) (effects (font (size 1 1))))
                      (instances (project "design" (path "/{sheet}" (reference "{pw}") (unit 1)))) )''')
                    continue
                body.append(f'''(global_label "{spec["nets"][p]}" (shape bidirectional) (at {x + dx:.3f} {y - dy:.3f} {angle})
                   (effects (font (size 1.27 1.27)) (justify {"right" if angle else "left"})) (uuid {uuid.uuid4()}))''')
    sch.write_text(
        f'(kicad_sch (version 20231120) (generator "revised3") (uuid {sheet}) (paper "A4") (lib_symbols\n'
        + "\n".join(libs.values())
        + ")\n"
        + "\n".join(body)
        + '\n(sheet_instances (path "/" (page "1"))))\n'
    )


def roundtrip(spec, symbols, case, folder):
    # The XML is the only source of pin connectivity and component values on the return path.
    sch = folder / "design.kicad_sch"
    draw(spec, symbols, sch)
    components, nets = export(sch)
    if nets != spec["nets"] or set(components) != set(symbols) - set(spec["power"].values()):
        raise ValueError("XML connectivity or symbol count changed")
    rows = []
    for ref, pp, expected in spec["devices"]:
        uid = pp[0].split(":")[0]
        part, value = components[uid]
        if part != symbols[uid]["lib_id"] or value != expected:
            raise ValueError("XML value or library ID changed")
        rows.append([ref, *[nets[p] for p in pp], value])
    wire = (
        "* From KiCad XML plus external test fixture\n"
        + "\n".join(" ".join(x) for x in spec["fixture"] + rows)
        + "\n.end\n"
    )
    ev = evaluate_text(wire, case, folder / "remapped")
    return ev.passed


def deliver(text, parts, bindings, case, folder, catalog):
    spec, devices = project(text, parts, bindings)
    if spec["issues"]:
        raise ValueError(",".join(spec["issues"]))
    spec["power"] = {n: rail(n) for n in sorted(set(spec["nets"].values())) if rail(n)}
    # Fixtures may supply rails absent from a parts list. Keep their provenance distinct.
    spec["rail_sources"] = {}
    for name in set(spec["power"].values()):
        if name in devices:
            raise ValueError("power UID collision")
        matches = [u for u, p in parts.items() if p and p["lib_id"] == name]
        spec["rail_sources"][name] = matches or ["fixture"]
        devices[name] = parts[matches[0]] if matches else catalog.lookup(dict(search_query=name))
        if not devices[name]:
            raise ValueError("missing power symbol")
    save(folder / "projection.json", spec)
    save(folder / "symbols.json", devices)
    if not roundtrip(read(folder / "projection.json"), read(folder / "symbols.json"), case, folder):
        raise ValueError("joint gate failed")
    return metrics(folder / "remapped")
