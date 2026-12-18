# Platform View control protocol

Run one fresh, permission-free local application in a separate API 30 default x86-64 emulator. The manifest targets API 29. Use android.app.Fragment and ordinary View tags. Supply only the hardcoded literal `blue`. Do not read device or account identifiers. Collect only the six named Boolean observations.

After initial resume, post two synchronous framework transactions. The first Fragment creates a View, writes its tag and returns the reference. In onViewCreated, compare the callback argument to the retained reference using Java reference equality and independently compare the tag using String.equals. Check the retained reference directly, copy its tag to a newly constructed View, clear the callback argument's tag, and compare the cleared, copied and null references. The explicit null argument is passed to the comparison helper only. The second Fragment returns null. Sample its creation and callback flags immediately after commitNow completes.

| Event | Reference same | Tag equals blue |
|---|---|---|
| handoff | true | true |
| same_reference | true | true |
| cleared | true | false |
| copied | false | true |
| null_argument | false | false |

For null_return expect created=true and consumed=false. Require each observation exactly once and in order, including the final flags. Preserve mismatches. Do not repeat completed measurements. The app does not reference the earlier fixture, AndroidX or any analysis tool. The question concerns Java object and tag behavior on this single platform runtime only.
