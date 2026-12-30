"""Classify every previously blocked op-amp record from its symbol, binding and accepted SPICE."""

from collections import Counter
import re, json
from archive import FINAL, read, deck
from r2_common import table, statements
from revised_delivery import PORTS
from r4_loop import R4
from paired_stats import rows


def run():
    records = []
    for x in rows("revised3/signed_replay/history.csv"):
        if x["status"] != "blocked":
            continue
        folder = FINAL / "records/units" / x["model"] / x["task"] / x["repeat"] / "full"
        rec = read(folder / "record.json")
        end = rec["attempts"][rec["selected_attempt"] - 1]
        assert rec["passed"]
        txt = deck(folder, end)
        lines = statements(txt)
        [mos] = [r for r in lines if r[0].startswith("M")]
        [led] = [r for r in lines if r[0].startswith("D") and r[-1] == "LED"]
        bindings = read(folder / "component_bindings.json")
        retrieved = read(folder / "retrieved.json")
        links = {
            b["spice_reference"].upper(): b["physical_uid"] for b in bindings if b["spice_reference"]
        }
        uid = links.get(mos[0])
        matched = bool(uid)
        if not matched:
            options = [
                k
                for k, v in retrieved.items()
                if v
                and set(re.findall(r'\(name\s+"([^"]+)"', v["raw_symbol_definition"])) == {"D", "G", "S"}
            ]
            assert len(options) == 1
            uid = options[0]
        part = retrieved[uid]
        lib = part["lib_id"]
        raw = part["raw_symbol_definition"]
        pins = re.findall(r'\(name\s+"([^"]+)".*?\(number\s+"([^"]+)"', raw, re.S)
        model = mos[5]
        file = folder / f"attempt_{end['attempt']}/evaluation/fixed_models.cir"
        models = file.read_text()
        provided = re.findall(r"(?im)^\s*\.model\s+(\S+)", models)
        provided = [s.upper() for s in provided]
        leds = [k for k, v in retrieved.items() if v and v["lib_id"] == "LED"]
        assert model == "EDA_NMOS" and model in provided and {s for s, n in pins} == {"D", "G", "S"}
        assert bool(not leds) == ("unresolved_binding" in x["reason"])
        records.append(
            dict(
                task=x["task"],
                model=x["model"],
                repeat=x["repeat"],
                mos_ref=mos[0],
                uid=uid,
                ref_bound=matched,
                symbol=lib,
                pins=json.dumps(pins),
                simulation_model=model,
                generic_model_present=model in provided,
                part_named_model_missing=lib.upper() not in provided,
                missing_DGS_names=not {"D", "G", "S"} <= {s for s, n in pins},
                missing_verified_map=lib not in PORTS,
                terminal_count_diff=len(pins) != len(mos[1:5]),
                source=mos[3],
                body=mos[4],
                independent_body=mos[3] != mos[4],
                led_ref=led[0],
                missing_LED_symbol=not leds,
                reason=x["reason"],
                evidence=str(file.relative_to(FINAL)),
            )
        )
    assert len(records) == 19
    table(R4 / "ports.csv", records)
    out = []
    for task in ["eda_037", "eda_209", "all"]:
        group = [x for x in records if task == "all" or x["task"] == task]
        out.append(
            dict(
                task=task,
                n=len(group),
                symbols=json.dumps(Counter(x["symbol"] for x in group)),
                **{
                    k: sum(x[k] for x in group)
                    for k in (
                        "generic_model_present",
                        "part_named_model_missing",
                        "missing_DGS_names",
                        "missing_verified_map",
                        "terminal_count_diff",
                        "independent_body",
                        "missing_LED_symbol",
                        "ref_bound",
                    )
                },
            )
        )
    table(R4 / "ports_summary.csv", out)
    print(out)


if __name__ == "__main__":
    run()
