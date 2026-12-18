# RQ1 on the revised Activity generator

We exported 447 HSM/Rules entry methods from 20 APKs with the December 15 dynamic placement variant. Each policy uses the same 447 graphs. The results concern synthetic control flow and direct invocations. We did not install or execute APKs, measure speed, or run a downstream analyzer.

## Replay

From the repository root, run `python -B -X utf8 syncdmm/verify.py --only paths` with Python 3.11 or later. The checker regenerates the nine files under `results/` and the [post hoc sequence comparison](sequences.json) in a temporary directory. It checks the results against the archived files. The unit tests cover membership updates, receiver ordering, loop revisits and short inputs.

The [exporter](../../src/rev8/ExportEntries.java) and [build guide](../../GENERATOR.md) describe how to generate units for a new APK. The archived receipts retain JVM options, output hashes and per-job memory samples. Machine-specific command paths are omitted. The diagnostics files contain the original exporter summaries. The reference directory holds the APK hashes, method rows and development endpoints used for cross-checks.

## Inputs and collection

The source hashes in `exports/build.json` identify the compiled sources. Gen8 SHA-256 is `22b99e387cd61da9c6cdb033da6279b13bcd4931b8f1411bfff44d2fd7bff1bc`. The JVM uses `-Dpdmm.dynamicPlacement=true`, `-Dpdmm.runtimeApi=29` and each APK's explicit `-Dpdmm.targetSdk`, extracted by aapt from that APK. Targets were 28 for three packages, 29 for eleven, and 30 for six. All select AFTER_STOP for an eligible save. The runtime value selects the generator's schedule, independently of the platform stubs used by Soot.

The exporter uses the existing Soot setup, callback and host discovery, and generator. It records each synthetic Jimple unit in order, replacing printed label targets with zero-based unit numbers. A TSV row gives position, target (-1 for none) and statement text. ENTRY records give the class, kind, result of default Soot Body.validate(), and number of data formals. SPLICED records identify classes already incorporated into generated Activity entries. All 447 generated bodies passed default validation. One APK load, app.fedilab.openmaps, logged a Soot type-promotion diagnostic in a Kotlin collection method. Its 18 generated entries passed the body checks. This local check cannot establish completeness of APK loading or correctness of all framework behavior.

All 20 original APK SHA-256 values and all 447 (APK label, class, component kind) tuples match the earlier cohort. The replay also checks that the original non-Activity Shared and Indexed forward counts and site counts equal the new non-Activity Shared and Stream counts. Other graph counts can change because the Activity construction changed.

One JVM ran at a time for this cohort. Each job has a 6 GiB heap limit and a 300 s timeout. A job waits for at least 10 GiB available and stops below 3 GiB. The receipts retain samples of elapsed seconds, process RSS bytes and available physical bytes at a nominal 0.5 s interval. The smallest sampled available memory was 38,915 MiB and the largest sampled process RSS was 2,421 MiB. Other work could run concurrently. These observations document collection conditions only.

## Counting rules

The three policies share all emitted statements, including explicit assignments, callback sites, receiver bindings and data guards. An Activity reads a fresh position at each executed Boolean load. The cursor advances on a **read**, including loads inside loops. A repeated test of an existing local consumes nothing. Other components use a fixed array index for each emitted Boolean load, even on a revisit.

- **Shared** constrains the array to at most one zero position, equivalent to choosing one integer selector or a value outside the consumed range. Explicit assignment of zero to a membership local does not spend this choice.
- **Independent** relaxes tests of an Activity attachment value while it comes from an input. The same local can then permit creation and skip start, or the reverse. Once a membership update assigns a literal 0 or 1, every later test must respect it until another assignment. Ordinary Activity choices already read separate stream positions. Non-Activity loads keep their fixed indices.
- **Stream** preserves the actual loaded value until a subsequent assignment. A successful addition sets the membership local to one. Removal sets it to zero and clears the receiver. A nested transaction uses a separate receiver and guard.

We count sequences of conditional positions and outcomes from entry to the ordinary return, leaving invoked bodies out and assuming normal completion of each invocation. Static sites are non-constructor invocation statements scoped to a single APK and entry. Prefix coverage includes visits on paths cut at the transfer budget. A transfer to an earlier or equal position consumes one unit. Budgets zero and one apply to all component kinds. Input arrays are non-null and sufficiently long. At most twice the number of static loads suffices for a single backward transfer. A path can take the ordinary return with the initialized result still null. In contrast, an explicit return-null instruction signals insufficient inputs. There are 191 such instructions across 157 entries. Deliberately providing zero capacity reaches the short-input exit on all 150 Activity entries. Seven standalone Fragment entries have an epoch-capacity exit, also reached in focused checks.

The main setting gives the initial Activity Bundle and actual onCreateView results non-null values. Other assignments and null tests use the generated local values. Five entries have data-dependent null tests beyond the capacity checks. Setting both inputs to null preserves all path counts and costs each policy one site on forward returning paths and prefixes. At budget one only Shared loses that site. This sensitivity does not enumerate possible callback data.

The evaluator memoizes returning suffix count, count with a call, site sets and receiver classifications by position, budget, live Boolean values, selector usage, nullness and receiver state. On unconstrained fresh reads it defers choosing a value until a test. Explicit enumeration in `replay.py` uses an independent loop over the emitted units with explicit cursor and input values. It checks all 447 entries for Shared at both budgets and Stream at budget zero. It also checks all 33 eligible entries for Independent at zero and Stream at one. It checks exact site sets as well as counts. The largest combinatorial totals rely on dynamic programming.

| Backward transfers | Policy | Returning paths | With a call | Returning sites | Prefix sites |
|---|---|---:|---:|---:|---:|
| 0 | Shared | 900 | 301 | 10,174 | 13,594 |
| 0 | Independent | 243,613,892,411 | 243,613,552,869 | 13,571 | 13,631 |
| 0 | Stream | 73,203 | 72,127 | 13,571 | 13,631 |
| At most 1 | Shared | 1,050 | 451 | 10,399 | 13,627 |
| At most 1 | Independent | 14,829,442,893,052,521,685,811 | 14,829,442,893,038,669,705,747 | 13,631 | 13,631 |
| At most 1 | Stream | 1,151,422,363 | 1,151,415,783 | 13,631 | 13,631 |

Of the 3,397 forward returning sites gained from Shared to Stream, 198 are in Activities and 3,199 in standalone Fragments. Shared already reaches 3,360 of those sites on prefixes. Stream's 60 sites outside forward returning paths are 58 onStart and two onRestart sites in the restart block. Allowing one backward transfer covers all of them.

## Receiver checks and placement witnesses

The 82 Activity entries with retested attachment values contain 106 attachment inputs and 210 explicit writes for dynamic changes. Independent and Stream cover the same 8,941 sites on returning forward paths in these entries, with medians of 2,177 and 41 paths per entry.

The direct receiver check applies to 33 entries in five APKs that emit all six calls onActivityCreated (C), onStart (S), onResume (R), onPause (P), onStop (T), onDestroy (D). These entries have one common projected template. Each allocation starts a separate local lifetime. Calls without an allocation, calls after destruction, out-of-order calls and unfinished lifetimes are classified by the first violation. Clearing or overwriting a live receiver also leaves an unfinished lifetime. Complete sequences match `CSR(PR)*PT(SR(PR)*PT)*D` for each allocation. Repeated resume and restart are relevant at the second budget. A path with no allocated Fragment is recorded separately. The other 414 entries, including 49 of the 82 with repeated tests, remain unscored under this six-call criterion.

With zero transfers, Independent admits 71,841 paths in these 33 entries. Of these, 34,386 dispatch before allocation, 27,852 violate order, 6,534 leave an unfinished lifetime, 2,442 complete all lifetimes, and 627 allocate none. Stream admits 1,353 paths, of which 1,056 complete all lifetimes and 297 allocate none. Neither policy calls a receiver after its destruction in this subset. These checks are limited to projected direct calls.

For a complete six-call lifetime the two endpoints C and D are located relative to the actual ordinary skip around the running block. Stream and Independent can span the block, enter late, finish early or execute wholly inside it. Shared permits only early completion and a wholly nested lifetime. The historical development set has 172, nine, seven and one groups of the four kinds respectively. Matching these two endpoints yields 189 of 189 for Stream and Independent, and eight for Shared. This comparison uses a different corpus and the patterns that motivated the design. It does not check full event order, holdout generalization or identity across the two corpora.

## Results index

- `collection.csv` records inputs, orders, timing boundaries, memory observations and compressed export hashes.
- `entries.csv` and `applications.csv` retain counts at both budgets. The largest Independent totals exceed exact integer precision in spreadsheets and JavaScript. Read the CSV columns as exact decimal strings or Python integers.
- `gain_sites.csv` and `missed_sites.csv` report individual static units, declaring classes, callback names and prefix membership.
- `summary.json` groups outcomes by kind, eligibility and reuse, including the null sensitivity. `replay.json` lists the coverage of the independent interpreter.
- `placements.csv` retains each eligible entry's endpoint patterns. `witnesses.json` gives representative inputs, units, tested Boolean values and receiver operations. A question mark in an Independent input denotes a per-use relaxation. The explicit unit-value list is the witness for that policy. A plus denotes allocation and a period denotes clearing a local.
