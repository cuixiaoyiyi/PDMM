# RQ2 lifecycle consistency

Run this command from the repository root with Python 3.11 or later and assertions enabled.

```sh
python -B -X utf8 syncdmm/evidence/rq2/verify.py
```

The checks use the Python standard library and leave the files unchanged. They verify [SHA256SUMS](SHA256SUMS) relative to `syncdmm/evidence/`, check the frozen Java source hashes under `syncdmm/src/`, and replay the two experiments offline. They require no Android installation, Java runtime, APK or network access.

## What counts as a match

Both experiments use the same [generated graphs](../holdout_20261216/graphs/) for one host interval and up to three visits to the running region. A match preserves the complete event order, host boundaries and receiver identities after numbering receivers by first appearance within each class. The switch allows membership changes during the running region.

| Input | Count | Switch off | Switch on |
|---|---:|---:|---:|
| Emulator executions on one app | 40 | 11 | 33 |
| Individual receiver projections from those executions | 72 | 36 | 72 |
| JVM programs with insertion-order shutdown | 1,055 | 80 | 305 |
| Same programs with reverse shutdown | 1,055 | 65 | 290 |

**Device recordings.** [Probe.java](../device_20261216/Probe.java) exercises two platform Fragment classes on API 30, targeting SDK 29. The [device check](../device_20261216/evaluate_device.py) recomputes projections, scores, alternative host checkpoints and 40 reversed start/resume controls from the [recordings](../device_20261216/recordings/). Both settings reject every control. See the [device protocol](../device_20261216/protocol.md).

**JVM programs.** [Programs.java](../holdout_20261216/Programs.java) generates inputs independently of the model. The [audit](../holdout_20261216/audit.py) interprets the exported Jimple for all 18,016 bounded Boolean inputs across four graphs and verifies all 11,637 retained witnesses. It checks recorded decisions and regenerates the negative controls. Both switch settings reject all 5,271 controls in the primary comparison. The X-only results reuse 94 programs. The [JVM protocol](../holdout_20261216/protocol.md) specifies the grammar and bounds. The synthetic orders do not establish Android behavior.

**Post hoc comparison.** Run `python -B -X utf8 syncdmm/evidence/rq2/check_joint_orders.py` to show the [full comparison](joint_orders.txt). The 40 executions yield 36 distinct orders and 24 pairs of individual projections. With membership changes, 41 model orders have an observed projection pair. Of these, 30 match recorded joint orders. Android feasibility remains unknown for the other 11. Six observed joint orders are missing.

The original protocol records and seals preserve the historical relative file names and local timestamps. They document the sequence of work without external registration. The replay uses the archived graphs and events. Recollecting device events and rebuilding Jimple require separate tools. The original collection, build and scoring scripts referenced by the seals are omitted where the portable checks replace them.
