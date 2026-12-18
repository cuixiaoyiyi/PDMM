# SyncDMM results and replication

The December 2026 study used the [revised symbolic generator](src/rev8/Gen8.java). Its SHA-256 digest is `22b99e387cd61da9c6cdb033da6279b13bcd4931b8f1411bfff44d2fd7bff1bc`. The [generator guide](GENERATOR.md) covers source checks, Java tests and new exports. Run `python -B -X utf8 syncdmm/verify.py` from the repository root to check the saved observations.

## RQ1. Which paths do branch constraints admit?

[Table 2 and Figure 3](evidence/predicate_20261216/) use the same 447 methods under three predicate policies. At zero backward transfers, Shared admits 900 returning paths and Stream admits 73,203. The receiver comparison uses two nested subsets.

- In 82 Activity callers that retest membership, Independent and Stream reach the same 8,941 non-constructor invocation sites on returning paths.
- In the 33 callers containing all six selected callbacks, Independent admits 34,386 paths with a call before allocation and Stream admits none. Both policies retain the same seven complete, nonempty projected orders per caller. The [post hoc comparison](evidence/predicate_20261216/sequences.json) also retains explicit host calls and visits to the running region.

The path model assumes sufficient input capacity and normal callback returns. These counts describe the generated caller. Constraints inside application callbacks can restrict execution further.

## RQ2. Which observed callback orders are represented?

The [host regression](regression_20261216/) checks 107 complete and 37 partial Activity sequences from the development cases. [Figure 4](evidence/rq2/) compares fixed and changing membership within the same host template. On a separate API 30 app, exact joint matches increase from 11 to 33 of 40 executions. All 72 individual projections match with membership changes, while six of the 36 distinct joint orders remain outside the model. Sibling classes run in a fixed order.

The independent JVM comparison covers 1,055 programs under a specified ordering rule. Matching improves from 80 to 305 programs. The synthetic programs exercise representational limits, including multiple live receivers of one class. The Android observations and JVM programs have separate denominators.

## RQ3. Which objects are shared, and how many data parameters are saved?

The [binding audit](evidence/binding_validation_20261215/) compares roles within process generations. The two attachment overloads each have 329 host comparisons. In 72 non-null creation and save pairs, the identity hashes differ. In 72 in-process handoffs they agree. [Generated-code tests](regression_20261216/) check nine binding groups. The device observations and tests address different parts of the argument-passing rules.

[Figure 5 and Table 3](evidence/revision_20261216/) count data formals across generated methods. Arrays count once and the control array is excluded. With host synchronization, binding by role reduces the pooled count by 0.46% in the 206-app main sample and 1.28% in the 85-app Fragment-rich sample. The median reduction per app in the latter is 19.61%. Three applications account for 62.04% of its initial slots, so the pooled percentage gives them much greater weight.

## RQ4. How does the caller affect Androlic's work?

[Figure 6 and Table 4](evidence/revision_20261216/) use 20 apps and five configurations. Each app and configuration has five timed JVMs and one separate instrumented counting run. All have a budget of 500 work items per method. One item can visit multiple statements. The four wall-time comparisons against Fixed/PerArg show no significant difference after Holm correction.

The count-only visits fall below, within and above the five-run ranges for 52, 33 and 15 of the 100 pairs, respectively. The timing and counting records remain separate. The timing study used a shared host. The sensitivity analysis excludes seven overlapping measurements.

## Scope and provenance

The [earlier FlowDroid adapter](evidence/p4_20261216/) is evaluated separately. Its marker scores and report counts belong to the discussion. The four research questions concern the symbolic generator.

The sources, exported units, recordings and measurement rows come from the December 16 validation snapshot and the subsequent order and count checks. The public layout omits workstation paths, binary dependencies, APKs, signing material and private build logs. Checksums cover the distributed files. Use [the dependency manifest](../dependencies/manifest.json) and [corpus information](../docs/DATA.md) for earlier inputs. The offline checks do not repeat device collection or rerun the timed campaign. Matching an order and checking a binding separately cannot establish that one path reproduces both the observed order and the final field value.
