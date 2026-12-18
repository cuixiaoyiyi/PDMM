# Data parameters and analysis cost

From the repository root, run both checks with Python 3.11 or later. The scripts use only the standard library, read the adjacent files and write results to the console.

```sh
python -B syncdmm/evidence/revision_20261216/verify.py
```

For RQ4 alone, run `python -B syncdmm/evidence/revision_20261216/finish_cost.py`. Its optional `--verify DIR` selects a copy of `cost_verified/`.

## RQ3 data parameters

- `results/matches.csv` lists 305 first attempts by APK digest, their disposition and per-application totals. Blank values indicate unavailable measurements. The 206 main and 85 Fragment-rich (`Expanded`) applications with six complete exports define the primary samples. The two successful retries in `retries.json` stay outside them.
- `results/components.csv.gz` contains 38,913 generated bodies. Each data array contributes one formal. The control array is excluded. The check sums formals by application, schedule and policy and requires matching component sets across policies within a schedule.
- `results/reductions.csv` covers the current and previous exports, including common APKs. Pooled reductions use total slots. Per-app percentages require a positive PerArg baseline. Under HSM, Rules saves 168 of 36,874 main slots (0.46%) and 5,536 of 433,390 expanded slots (1.28%). The expanded median per app is 19.61%. The sensitivity check excludes apps with input type diagnostics in `resources.csv`.
- `membership/` contains independent inventories and component rows for the 20 cost-study apps. The off export covers Fixed and HSM without membership changes. The on export covers HSM with changes. The 2,748 shared bodies match the primary export. The remaining 1,341 HSM-off bodies support the ablation. Remove the primary label prefix `real__` to join these tables.

## RQ4 analysis cost

In `cost_verified/`, `timed.csv` gives five fresh JVMs per app and configuration. `count.csv` gives one separate instrumented run per cell. Join each to its `*_entries.csv` by label, configuration and repetition. The budget limits admitted work to 500 items per method. A statement may contribute once per method to the visit sum. Returns include early exits for insufficient inputs.

The verifier reconstructs `app_medians.csv`, `configurations.csv`, `paired.csv` and `summary.json`. Two-sided signed-rank tests use paired app medians, exact sign enumeration, midranks for ties and zero differences omitted. Holm adjustment spans 68 contrasts. HSM/Rules has median ratios of 0.995 for wall time and 1.045 for visits versus Fixed/PerArg. All four adjusted wall-time p-values are 1.000.

The counting run falls below, inside or above the five-run visit range in 52, 33 and 15 cells. The median absolute difference from the timed median is 3.5 statements. `background.json` supplies two shared-host activity intervals for a separate sensitivity check. The main tests retain all 500 runs.

These checks replay exported measurements. They do not rebuild APKs, rerun Soot or Androlic, or independently validate the original binaries. `jobs.csv` and `logs.csv` contain metadata and digests only. `gc_events.csv` records collection measurements. Final heap occupancy follows the requested major collection.
