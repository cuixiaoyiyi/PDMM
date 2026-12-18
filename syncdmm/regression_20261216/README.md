# Activity scheduling and receiver binding regression

This regression checks the December Gen8 source with `pdmm.dynamicPlacement=true`. Its SHA-256 is `22b99e387cd61da9c6cdb033da6279b13bcd4931b8f1411bfff44d2fd7bff1bc`. Run the following from the repository root.

## Replay archived observations

```sh
python -B syncdmm/regression_20261216/replay.py
```

The Python replay checks the saved graphs and all input hashes, reconstructs each Activity witness and tests it by concrete execution. It compares the reconstructed witnesses and controls with the recorded rows. For the nine binding groups it verifies the archived Java results. The separate Java command below executes these groups again.

| Check | Recorded outcome |
|---|---:|
| Closed sequences matched through destruction | 107 / 107 |
| Prefixes matched with a normal completion | 37 / 37 |
| Adjacent stop and save swaps rejected | 144 / 144 |
| Strictly truncated inputs returning null | 901 / 901 |
| Synthetic order controls with the expected outcome | 100 / 100 |
| Java binding groups passed | 9 / 9 |

The 36 archived AndroidX cases supply 1,596 checkpoints. The primary projection uses eleven callbacks on a synthetic HSM PerArg Activity at runtime and target API 29. This host contains no Fragment. The schedule fixtures do not exercise membership changes. The Rules binding fixtures separately test a late addition and removal followed by a new receiver of the same class. They check receiver identity, state inputs, returned Views and teardown.

These retrospective tests concern the supplied synthetic fixtures and projected callbacks. They leave application-level reachability and the cause of historical analysis failures open.

## Regenerate with Java

```sh
python -B syncdmm/regression_20261216/build.py --jdk /path/to/jdk8 --jars dependencies/jars
```

The portable runner compiles the [release sources](../src) shared with the fixtures and both Java tests. It compares all 18 schedule graphs, four Jimple bodies and nine binding messages to the archive. The file comparison accepts either CRLF or LF because Java's `println` uses the platform line separator. The runner writes only to a new or empty output directory, by default `build/syncdmm/regression`. See the [build guide](../GENERATOR.md) for prerequisites.

## Provenance

[build.json](build.json) and [summary.json](summary.json) retain the original collection and replay records, including the script hashes from December 16. [portable.json](portable.json) pins both unmodified records and the release scripts. The portable replay reports its own script digest and checks every other summary field against the original. [provenance.json](provenance.json) identifies inputs by their paths in the original validation archive. All archived Java inputs, comparison graphs, traces and expected outputs retain their recorded bytes.
