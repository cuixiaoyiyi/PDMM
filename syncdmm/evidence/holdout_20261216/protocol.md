# Synthetic holdout protocol, 16 December 2026

This study freezes a previously authored Gen8 variant before introducing new independent synthetic callback programs. This is a new JVM challenge. It does not use a retrospective split of FragBench or previously emitted app graphs. Seven separately named API 30 p5 traces were located while checking for external sources. The case overlaps the old benchmark. No p5 data enter this experiment. A separate new-device study, if available, may use the frozen comparison interface with a separate denominator.

## Frozen target

Use the source JSS-LaTeX/evidence/lifecycle_validation_20261215/placement/variant/rev8/Gen8.java with SHA-256 22b99e387cd61da9c6cdb033da6279b13bcd4931b8f1411bfff44d2fd7bff1bc, unchanged. Use the corresponding ActivityOrder.java from revision_20261215/candidate and the existing Kinds.java and FragmentHosts.java, with the project DMMPP dependency jars. Model runtime API 30, application target 29, HSM, RULES and both values of pdmm.dynamicPlacement. Use synthetic platform host A, dynamically eligible fragment role X alone or roles X and Y registered in that order. Neither class is limited to host creation. Retain every exported Jimple unit, require Body.validate(), and use only normally returning paths with one host instance and one host running interval. Do not adjust the generator, roles, order, budget, or oracle based on mismatches.

## Independent programs

Before testing, compile an isolated plain Java program generator with no Soot, graph or Gen8 dependency. Enumerate all legal source programs with zero through three commands for each initial registration list [], [X], [Y], [X,Y], [Y,X], [X,X]. There are six command choices per step. Add X or Y, remove the oldest live X or Y, or launch and immediately close a temporary X or Y. Suppress removal of an absent role. Retain all legal programs, including repeated projections. Each allocation has a distinct ID. Host start advances all registered receivers one phase at a time in insertion order. Newly added receivers catch up before the next command. Explicit removal closes that receiver. Ordinary shutdown advances all remaining receivers one phase at a time, in insertion order for the primary endpoint and reverse insertion order as a separately reported sensitivity condition. These are deliberately varied synthetic schedules, with no claim of Android legality beyond the stated contracts.

The program source is independent of control-bit positions and generated graph reachability. Both cohorts will be materialized and hashed before running the comparison. The X-only stratum requires initial and command words over X alone. Use the XY graph for the full cohort, including programs with no X or no Y. X-only is a separate overlapping stratum. No random seed or train/test subsampling is used.

## Comparison

Every observation is a JSON Lines object with case and events. Each event is [role, receiver, callback], with roles A, X, Y and stable receiver IDs. One host contributes onPostResume and onPause. A fragment contributes onActivityCreated, onStart, onResume, onPause, onStop and onDestroy. The initial fragments receive the first three phases before the opening marker. At ordinary shutdown fragment pauses precede the host pause marker. Stop and destruction follow that marker. Only this projection is scored. Compare the entire ordered sequence, mapping fresh receiver IDs to first-appearance numbers within each role. No subsequence matching, edit distance, or interleaving rearrangement.

Enumerate initial membership of each eligible role and every binary combination of dynamic membership changes and temporary nested allocations on zero through three running visits. Fix one construction, no restore, no transient pause, no save, no restart, one destruction and a normal return. The fixture exposes no restore or save callbacks. There are ample entries in each fragment state input stream. The interpreter must abort on out-of-bounds access or unrecognized operations. A non-null host return is required. Check all successful projected executions for a complete six-event sequence on every allocated fragment, no dispatch before allocation or to a retired receiver, and precisely one ordered host marker pair.

Primary endpoint per cohort and switch value is the number of source programs whose complete canonical projection has at least one concrete input witness. Also report unique projected words, support with the switch off and on, missing cases, and newly reached words. Synthetic control counts are descriptive. For each nonempty program swap the first receiver's start and resume, append a pause on a destroyed receiver, remove the first receiver's creation checkpoint, and change its destruction to a new receiver ID. For every program reverse the two host markers. All such controls must be rejected. Report any exception. Preserve failures and all case-level verdicts. Success on selected cases is not a universal conformance claim.

## Reproduction and chronology

The first local seal records this protocol and target source digests. A second seal records all program inputs and the implementation used for comparison before evaluating coverage. The timestamps and SHA-256 files document the local sequence of work. They are not an externally timestamped registration. Existing archived data are excluded. Any new external interval observations must remain separate from the JVM cohort.

Command for separately supplied projected records from this directory

    python -B compare.py YOUR.jsonl --roles XY --output YOUR-results.json

For a single-fragment template substitute --roles X. The comparison ignores extra case metadata. Inputs must already contain exactly the requested projection. One interval per row is required. The chosen bound and template limitations apply even when supplied records originate on a device.
