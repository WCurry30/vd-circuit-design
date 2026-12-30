"""Separate symbol substitution probe. Keep the public simulation model, never change the binding score."""

from r8_run import OUT, read, save, CASES
from r9_summary import load, write
from r3_symbols import roundtrip, metrics
from r9_catalog import Catalog
import re, copy

base = OUT / "revised11"
folder = base / "physical"
folder.mkdir()
c = Catalog()
parts = {k: c.exact(k) for k in ["PN2222A", "P2N2222A", "2N2222", "2N2222A", "Q_NPN_CBE", "Q_NPN_EBC"]}
save(folder / "catalog.json", parts)


def roles(part):
    raw = part["raw_symbol_definition"]
    pins = re.findall(r'\(name\s+"([ECB])".*?\(number\s+"(\d+)"', raw, re.S)
    assert len(pins) == 3 and set(dict(pins)) == set("ECB") and {v for _, v in pins} == set("123")
    return "".join(k for k, v in sorted(pins, key=lambda x: x[1]))


assert roles(parts["PN2222A"]) == roles(parts["Q_NPN_EBC"]) == "EBC"
assert roles(parts["Q_NPN_CBE"]) == "CBE"
assert "Package_TO_SOT_THT:TO-92_Inline" in parts["PN2222A"]["raw_symbol_definition"]
rows = []
arms = []
for r in load(base / "unified/delivery.csv"):
    if not (r["core"] == "1" and r["binding"] == "symbol_only"):
        continue
    tid = r["trial_id"]
    src = base / tid
    old = src / f"attempt_{len(read(src / 'history.json'))}" / "core"
    before = metrics(old / "remapped")
    for order, lib in [("EBC", "PN2222A"), ("CBE", "Q_NPN_CBE")]:
        spec = read(old / "projection.json")
        syms = read(old / "symbols.json")
        dest = folder / order / tid
        count = 0
        for dev in spec["devices"]:
            ref, pins, value = dev
            if value != "2N2222":
                continue
            uid = pins[0].split(":")[0]
            original = roles(syms[uid])
            assert original == "EBC"
            assert pins == [uid + ":" + str(1 + original.index(role)) for role in "CBE"]
            nets = [spec["nets"][key] for key in pins]
            dev[1] = [uid + ":" + str(1 + order.index(role)) for role in "CBE"]
            links = dict(zip(dev[1], nets))
            spec["nets"].update(links)
            count += 1
            [mp] = [m for m in spec["mappings"] if m["uid"] == uid]
            mp.update(lib=lib, connections=links, source="separate_pin_probe")
            syms[uid] = copy.deepcopy(parts[lib])
            assert roles(syms[uid]) == order
            rows.append(
                dict(
                    trial_id=tid,
                    uid=uid,
                    model=value,
                    prior=original,
                    pinout=order,
                    symbol=lib,
                    spice_order="CBE",
                    pin_numbers=",".join(k.split(":")[1] for k in dev[1]),
                    nets=",".join(nets),
                    identity_verified=0,
                )
            )
        assert count
        save(dest / "projection.json", spec)
        save(dest / "symbols.json", syms)
        assert roundtrip(spec, syms, CASES[r["task"]], dest)
        after = metrics(dest / "remapped")
        assert len(before) == len(after) > 0
        delta = max(abs(a - b) for a, b in zip(before, after))
        assert delta < 1e-6
        arms.append(
            dict(
                trial_id=tid, arm=r["arm"], lib=lib, pinout=order, count=count, delta=delta, verified_model=0
            )
        )
write(folder / "pins.csv", rows)
write(folder / "jobs.csv", arms)
print("trials", len(arms) // 2, "pin maps", len(rows), "max change", max(r["delta"] for r in arms))
