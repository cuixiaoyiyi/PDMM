# PDMM

**SyncDMM** constructs Android dummy main methods for static analysis. This repository contains the implementation and experiment data for *Semantic Consistency in the Construction of Android Dummy Main Methods*.

Android invokes callbacks that never call one another in application code. Consider an Activity that saves a field in `onStop` and a Fragment that changes it in `onPause`. Reaching both methods leaves three questions open. Is the Fragment still attached? Does the write precede the save? Do the two calls refer to the same Activity?

The [symbolic generator](syncdmm/src/rev8/Gen8.java) records Fragment membership across tests, schedules callbacks at host transitions and binds arguments to objects by role. [ActivityOrder](syncdmm/src/rev/common/ActivityOrder.java) selects the Activity schedule. [ExportEntries](syncdmm/src/rev8/ExportEntries.java) exports the resulting Jimple control flow.

## Verify the results

Run from the repository root with Python 3.11 or later and assertions enabled. The offline checks use only the Python standard library. They need no network, Android installation or Java runtime.

```sh
python -B scripts/check_integrity.py
python -B -X utf8 syncdmm/verify.py
```

The first command checks file sizes and SHA-256 digests. The second reconstructs results from saved graphs, callback observations and per-run records. It also checks the earlier FlowDroid adapter separately. To run one group, append `--only` followed by `generator`, `paths`, `orders`, `binding`, `cost` or `adapter`.

| Question | Inputs and checks |
|---|---|
| RQ1 · Control-flow consistency | [447 generated methods from 20 apps](syncdmm/evidence/predicate_20261216/), path constraints, coverage and receiver order |
| RQ2 · Lifecycle consistency | [Activity regression](syncdmm/regression_20261216/), [40 executions of a held-out app and 1,055 synthetic programs](syncdmm/evidence/rq2/) |
| RQ3 · Object identity and data parameters | [36 AndroidX cases and View controls](syncdmm/evidence/binding_validation_20261215/), [206 main and 85 Fragment-rich apps](syncdmm/evidence/revision_20261216/) |
| RQ4 · Analysis cost | [500 timed runs and 100 counting runs](syncdmm/evidence/revision_20261216/), with a budget of 500 work items per generated method |

See the [results guide](syncdmm/README.md) for the comparisons, denominators and limits of each check.

## Generate a dummy main method

Use JDK 8 and the pinned DMMPP dependency. The [build and export guide](syncdmm/GENERATOR.md) gives the dependency checks, Java regression commands and expected output format. For an APK targeting SDK 29, for example, run the following after installing the dependencies.

```sh
python -B syncdmm/build_generator.py --jdk /path/to/jdk8 --apk /path/to/app.apk --platforms /path/to/android-sdk/platforms --target-sdk 29 --out build/example
```

Set `--target-sdk` to the APK's declared target. The exporter writes `units.tsv` with a record for each generated method, its validation status, data parameters and numbered statements.

## Earlier PDMM experiments

The original [implementation](src/), [FragBench project](benchmarks/fragbench/), [measurement scripts](scripts/) and [saved experiments](experiments/data/) remain available. These experiments used an earlier symbolic generator and a separate FlowDroid adapter. The two versions both define `rev8.Gen8`. Compile them into separate directories.

```sh
python -B scripts/reproduce_results.py --output reproduced
```

This older command replays the earlier measurements. See [results](docs/RESULTS.md), [data definitions](docs/DATA.md), [build instructions](docs/REPRODUCTION.md) and [the November verification record](docs/VERIFICATION.md). The [archived p4 comparison](syncdmm/evidence/p4_20261216/) explains which parts of the FlowDroid reports can be checked.

See [source and dependency notices](NOTICE.md) for third-party materials.
