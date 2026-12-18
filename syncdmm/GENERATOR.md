# SyncDMM generator

This directory builds the December 2026 **JDK 8** generator for synthetic Jimple entry points. It coordinates Activity and Fragment callbacks, consumes Activity choices in execution order and tracks membership, saved state and returned Views per receiver. The exporter uses the HSM lifecycle and Rules parameter policy with dynamic placement enabled.

The historical [Gen8](../src/rev8/Gen8.java) and the [December Gen8](src/rev8/Gen8.java) both define `rev8.Gen8`. Build them separately. The commands below use only the December sources. The historical FlowDroid marker scores describe a different backend.

## Verify without Java

Run these commands at the repository root with Python 3.11 or later and assertions enabled. Both use only the standard library and leave the checkout unchanged.

```sh
python -B syncdmm/build_generator.py --check
python -B syncdmm/regression_20261216/replay.py
```

The [source hashes](src/SHA256SUMS) match the six inputs in the December 16 predicate export receipt. Four files also appear in the regression inputs. The first command checks both the hashes and the duplicate bytes. The second checks archived graphs, witnesses and binding records. See the [regression results](regression_20261216/README.md) for the scope of each test.

## Compile and rerun the Java tests

Supply a JDK 8 installation and the dependencies pinned in [the repository manifest](../dependencies/manifest.json). The exporter uses `DMMPP.jar`. The synthetic tests also use `Androlic_DMMPP.jar`. The wrappers accept `--jars DIR` if the files are outside `dependencies/jars`. They verify the JAR digests before compilation.

```sh
python -B syncdmm/build_generator.py --jdk /path/to/jdk8
python -B syncdmm/regression_20261216/build.py --jdk /path/to/jdk8
```

The default output directories are `build/syncdmm/generator` and `build/syncdmm/regression`. Use `--out` to select a new or empty directory for each repeat. The tests need no APK, Android SDK or device.

## Export one APK

The following example assumes the APK declares target SDK 29. Substitute its actual target and the Android SDK directory containing the platform subdirectories. The command compiles the generator and exports the entry points in one run.

```sh
python -B syncdmm/build_generator.py --jdk /path/to/jdk8 --apk /path/to/app.apk --platforms /path/to/android-sdk/platforms --target-sdk 29 --out build/syncdmm/example
```

The exporter selects the API 29 runtime profile used in the study. The target SDK determines the save order. This profile is independent of the platform stubs Soot uses to load the APK. Each invocation starts a fresh JVM with a 6 GiB heap limit.

Inspect `units.tsv` in the output directory. `ORDER` records the selected save order. `ENTRY` records the class, component kind, Soot validation outcome and data parameter count. The following rows give the unit index, branch target (−1 for none) and statement. `SPLICED` identifies Fragments incorporated into Activity entries. `DONE` gives entry and failure counts. The wrapper checks the order, counts and validation status and writes UTF-8 with LF line endings, as in the archived exports.

These are static projections. Exporting an APK neither executes its methods nor measures downstream analysis accuracy.
