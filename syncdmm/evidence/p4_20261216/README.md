# Earlier FlowDroid adapter

Run `python -B -X utf8 syncdmm/verify.py --only adapter` from the repository root.

[replay.py](replay.py) checks the earlier p4 callback observations and five call blocks. The configurations with argument sharing pass the returned View to the reader. All five missed the marker. The reports leave the point at which the analysis lost the value unresolved.

[receipt_subset.py](receipt_subset.py) pairs 180 run statuses with the 36 cases in [marker_cases.csv](marker_cases.csv). The recorded Full configuration reaches a marker F1 of 0.906 across all cases and 0.909 on the 30 cases with valid records for every configuration. These are marker-agreement scores for the earlier adapter. The [synthetic control](../binding_validation_20261215/marker_control/) tests the handoff independently.
