"""Isolate the archived PART designator failure without generating a new trial."""

import hashlib
import json
from pathlib import Path

from shared_spice_evaluator import NodeManifest, evaluate_deck
from spice_contract import component_bindings


def main():
    evidence = Path(__file__).resolve().parents[1] / "evidence"
    source = evidence / "archived_failures/gpt4o_eda005_r1/attempt_1/submitted.cir"
    preparation = json.loads((evidence / "archived_failures/gpt4o_eda005_preparation.json").read_text())
    bindings = component_bindings(preparation["plan"]["components"], preparation["retrieved"])
    replacements = {b["physical_uid"].upper(): b["spice_reference"] for b in bindings
                    if b["spice_prefix"] in {"R", "C", "L"}}
    lines = []
    for line in source.read_text().splitlines():
        parts = line.split()
        if parts and parts[0].upper() in replacements:
            parts[0] = replacements[parts[0].upper()]
            line = " ".join(parts)
        lines.append(line)
    output = evidence / "identifier_replay"
    output.mkdir(exist_ok=True)
    repaired = output / "typed_designators.cir"
    repaired.write_text("\n".join(lines) + "\n")
    target = {"metric": "gain_magnitude_v_per_v", "value": 10, "tolerance": 0.2}
    results = {name: evaluate_deck(path, NodeManifest("IN", "OUT"), target, output / name).as_dict()
               for name, path in [("original", source), ("typed_designators", repaired)]}
    report = {"scope": "deterministic diagnostic replay; not a new model-generation trial",
              "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
              "bindings": bindings, "results": results}
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({name: {key: result[key] for key in ("status", "passed", "measured", "detail")}
                      for name, result in results.items()}, indent=2))


if __name__ == "__main__":
    main()
