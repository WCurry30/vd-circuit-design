# Analog-LLM-Harness

![EDA Last pipeline overview](docs/figure1.png)

This repository contains the analog and board-level circuit generation framework, SPICE evaluation tasks, baseline adapters, KiCad export checks and anonymized records.

| Location | Contents |
|---|---|
| `framework/` | Planner, generation engine, family experts, retrieval catalog and schematic support |
| `revision/benchmark/` | Frozen requirements, device models, reference circuits and held-out controls |
| `revision/development/` | Shared evaluator, generation and repair components |
| `revision/r14/` through `revision/r22/` | Versioned experiment source and implementation changes |
| `experiments/` | Configurations, component data and offline analysis scripts |
| `experiment_results/final/` | Six-backbone comparison (2,520 trials), six ablations (360 trials), component and delivery records |
| `experiment_results/todaes/server36/revised14/replication/` | Original 50 new-topology trials and 100 additional trials with new seeds |
| `experiment_results/todaes/server36/revised22/` | Separate post-hoc active-subcircuit sensitivity check (60 trials) |
| `experiment_results/case_studies/` | KiCad/XML round trips and the board-level high-pass filter |

## Offline verification

Run from the project root with Python 3.10 or newer. The first three commands use the standard library. The remaining commands require Ngspice on PATH. Use a new output directory for the development controls.

```sh
python3 experiments/scripts/verify_package.py
python3 experiments/scripts/check_pairs.py
python3 experiments/scripts/heldout_table.py
python3 experiments/scripts/verify_transfer.py
python3 revision/development/verify_unified_gate.py --output /tmp/eda-gate-check
```

See [experiment documentation](experiments/README.md) for the study populations and regeneration commands. These checks use no model API. The versioned scripts preserve the research workflow, including host-specific dependencies and intermediate inputs. See [implementation notes](revision/README.md) before using them.

## Component catalog

Reassemble the database for retrieval with the following command. Use a separate writable copy for each process.

```sh
cat framework/chroma_db/chroma.sqlite3.gz.* | gzip -dc > framework/chroma_db/chroma.sqlite3
```

The generation framework uses the Python dependencies in `requirements.txt`. Use private environment settings for live provider access. The public sample contains placeholders. See `NOTICE`, `third_party/` and `baselines/` for provenance.
