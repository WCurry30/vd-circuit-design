# Study records

The main comparison uses six backbones, 20 electrical tasks, three runs and seven methods. The 360 ablation trials use V4 Flash. The separate component study covers 50 requirements. The records for each study overlap where a plan was reused. The reply labels in `final/combined/records.jsonl.gz` join to `calls.csv` and `aux_calls.csv`.

The two held-out sets each have ten requirements. `final/paper_data/held_trials.csv` records the first trial of each method on each requirement. The new-topology replication includes those same 50 new-topology trials and two additional runs. The existing-topology set has one run. Together the two sets contain 200 distinct trial slots across 20 requirements, all on DeepSeek V4 Flash.

Run `python3 experiments/scripts/analyze_replication.py` to regenerate the four held-out summary CSVs from anonymized records. Run `python3 experiments/scripts/transfer_diagnostics.py` with Ngspice to regenerate the terminal decision audit and the separate supply-node spelling check. Neither command requests new generations.
