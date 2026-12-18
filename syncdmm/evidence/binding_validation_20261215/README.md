# Object identity and View handoffs

Run `python -B -X utf8 syncdmm/verify.py --only binding` from the repository root. The three checks use Python 3.11 or later with the standard library.

## AndroidX callback records

The [audit](audit.py) groups callback checkpoints by case, process and generation. The [tests](test_audit.py) recompute the pairs from [the saved callback lines](trace_lines.json.gz), compare each row to [pairs.csv](pairs.csv) and check [the summary](summary.json). The inputs contain 6,716 checkpoints from 36 AndroidX cases. The audit retains both-null and one-null comparisons separately.

Identity hash codes can collide. Multiple comparisons in a process share events and receivers. The two attachment overloads each produce 329 comparisons with the host. The hashes agree in every comparison. The 72 non-null creation and save pairs have different hashes, while 72 in-process handoffs agree. Each number counts pairs within a specified role and interval.

## Separate controls

The AndroidX records omit the return from `onCreateView`. The [synthetic control](marker_control/) compares a Jimple interpreter with seven Java cases using a fixed tag. The [platform control](../view_control_20261216/) uses reference equality on one API 30 device run. Clearing the tag preserves identity and loses the marker. Copying the tag into another View preserves the marker and changes identity.

The [nine Java binding groups](../../regression_20261216/) check the revised generator. The [data parameter analysis](../revision_20261216/) counts formals across a different population of generated methods.
