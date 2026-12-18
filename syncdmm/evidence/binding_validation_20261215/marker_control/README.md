# A controlled View handoff

This local regression isolates a p4-style question. After a callback writes the fixed literal `violet` to a mock View and returns it, does the next callback receive that same object and see the tag? All values are synthetic. No Android runtime, device data, personal identifiers, application binary or network service is involved.

## Replay

In this directory, use Python 3.10 or later. The first command needs only its standard library and the accompanying evidence tree. The second also runs an independent plain Java program in source-file mode with a JDK 11 or newer. The recorded execution used JDK 17.0.1.

```text
python -B replay.py
python -B replay.py --java java
```

The first command checks the saved Java output and every visited instruction against paths.json. The second compares freshly executed Java output as well. Neither command updates evidence. To deliberately regenerate the saved records after reviewing a change, append `--record` to the second command. No class files are needed.

The replay reads ../generated/combined/nested.jimple and ../generated/combined/mixed.jimple, verifies their SHA-256 values against ../fixture.json, and executes the bounded paths from parameter binding through a normal, non-null return. It handles assignments, allocation, array reads, indices, conditional and unconditional jumps, invocations and returns. Other callback bodies and constructors are opaque. Mock implementations supply the View return and observe onViewCreated argument zero. The generated methods themselves are unchanged. Substitution and clearing occur in memory at the consumer boundary. MarkerControl.java implements the same cases directly with Java references, bypassing the Jimple interpreter.

| Scenario | Source | Reference compared with the producing receiver's View | Marker at consumer |
|---|---|---|---|
| pass | Return | Same | Present |
| replace | Return, then blank replacement | Different | Absent |
| clear | Return, then clear tag | Same | Absent |
| copy | Return, then copy tag to a new View | Different | Present |
| null_result | Null return | Consumer skipped | Consumer skipped |
| no_producer | Separate formal in mixed.jimple | Unobserved | Absent |
| sibling | Return, then substitute the outer Fragment's View | Different | Present |

The sibling case first checks the outer Fragment's unmodified handoff, then substitutes that tagged View for the nested same-class Fragment's return. The table and independent.csv show the second observation. paths.json records both observations, the exact control sequence, each visited one-based Jimple line and the local names at the two callbacks. Seven of seven selected paths agree with the independently run Java controls. This count includes intentionally incorrect handoffs that the checks must distinguish. It is a regression result on seven designed cases.

A copied tag or sibling substitution can preserve the marker even when reference identity fails. Clearing the tag can lose the marker on the correct object. A null return exercises the generated guard, whereas an absent producer exercises a separate formal argument. The original p4 execution and any historical analysis outcome are outside this experiment. These controls cannot establish why a historical miss occurred, whether a particular application path ran or how another backend binds a View.
