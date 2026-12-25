# Semantic oracle: does LabVIEW compute what the AIXML says?

Random, well-typed AIXML programs with a known result. The composer builds them, a running LabVIEW
runs them, every value is compared. It finds what a round-trip or an execution-state check cannot:
a document refused although LabVIEW runs it, a VI reported written that is broken, a wrong value,
a VI that kills LabVIEW on load.

| Script | Does | LabVIEW |
|---|---|---|
| `generate.py <dir> --count N --seed S [--nodes K] [--only 'A\|B'] [--each]` | programs, `expected.json` | no |
| `compose.py <dir> [--scripts <aixml-pylabview>] [--reread <dir>]` | the VIs; refusals grouped. `--reread` reads each VI back first: the EDIT route | no |
| `nettypes.py <dir> [--part 0/4] [--scripts ..]` | the composer's own type of every wire against the model's | no |
| `run.ps1 -Dir <dir> [-LoadOnly] [-Jobs]` | runs each once over ActiveX, `actual.json`; `-Jobs`: the runs of `jobs.json`, with inputs | yes |
| `compare.py <dir>` | broken VIs, and the FIRST wrong value of each program by the node that made it | no |
| `coercion.py <dir> [--report]` | LabVIEW's coercion table for every pair of numeric types | yes |
| `corpus.py pick\|pass\|rank\|load\|broken` | the EDIT route on NI's shipping examples: read, compose in place, read back; refusals ranked, silent changes listed, copies broken where the original runs | `load` + `run.ps1 -LoadOnly` |
| `edit_run.py setup\|build\|place\|score\|losses <dir>` | the 23 fixed EDITS of `edit_tasks.py` on NI's examples: is the change right, and did the rest stay? | `place` + `run.ps1 -Jobs` |

Run the Python scripts with the bundled interpreter (`bin/pylabview/python.exe -B`). 160 programs take
about a minute end to end. A program is reproducible from its seed.

**`run.ps1` can kill LabVIEW** - that is a finding, not an accident. Use a LabVIEW with nothing
unsaved in it. `last.txt` names the last program tried; the one that died is the first with an
`error` state in `actual.json`, and NI's log names it. Foreign VIs: `-LoadOnly`, never run them.

**Two files at one path need different times.** LabVIEW runs the code of the file before when path and size are the same
and the times lie 16 s or less apart (`docs/labview-state.md` 6). The server sees to it (`StaleLoads`); the scripts called
directly do not. `compose.py` and `edit_run.py place` set the time themselves, `aixml2vi.py` alone does not.

**A difference is a suspect, not a verdict.** Of the first ones most were the model's: `exp(-1e6)` is
0, a locale writes `0,5`, an array of 2D arrays is no LabVIEW type. Settle it in LabVIEW first.

`ops_subvi.py`: programs of several VIs. A callee is `c<height>_s<seed>_<n>.xml` (random pane on 4833,
callees calling callees, functional globals on uninitialised registers and Feedback Nodes), a typedef
`t_s<seed>_<n>.xml`; `compose.py` builds typedefs, then callees from the leaves up, then the programs.
Generate into a FRESH directory, a stale callee is a false refusal. Not modelled there: class or refnum
arguments, reentrancy, an error other than none, strict, nested or library typedefs, a number into an
enum terminal, malleable VIs. A callee's terminals all stand on its top-level diagram.

`ops_files.py` (file I/O) runs only with `ORACLE_FILES_DIR` set to a scratch folder, which it writes into.

`ops_classes.py`: 2-4 classes per program with a static getter, dynamic methods, random overrides and
Call Parent; objects through casts, arrays, dispatch loops, Select, cases and registers. `make_class.py`
writes the `.lvclass` files with no LabVIEW and no project (spec `k_s<seed>.json`, members `m<height>_<class>~<method>.xml`).
LabVIEW keeps every class it loaded: never run a directory twice, and run the edit route on a set whose original was not run.
Also: fields that hold an object of an earlier class, up to two interfaces with a method of their own, private and
protected members, accessors and class property nodes, To More Generic Class. `make_class.py` writes them all in the file.
Not modelled there: arrays of objects as a field, a non-default object as a field's default, community scope, class
libraries, dynamic accessors, a property node with an error wired in, interfaces with a default the class keeps.
Measured in LabVIEW: objects are equal when run-time class AND data are, whatever the wire's class; an unwired
input takes the DISPATCHED member's default; a failed cast answers 1448 and the target class's default object;
a static method's name must not repeat in a descendant; `New Data Value Reference` refuses an object outside its class.
Objects therefore stay out of value references, panel references, and constants that hold one inside a cluster or map,
and an object enters a For Loop by one tunnel (`tunnels_in`), the shape of the crash below.

Some class programs end LabVIEW 2026 on LOADING, or load with "VI failed to compile": its optimiser fails on an
object passed through nested For Loops, at random. ONE clean load proves nothing: load 60 copies or more
(`docs/labview-crash-signatures.md`, `dfir_26_3.dll+0x168EC`).

Not modelled: DQMH, network streams, timed loops, XNodes, NaN to integer.
The topic files model queues, notifiers, events, references, typedefs, disable, in-place and map/set
structures, waveforms, variants, complex and extended numbers; each names its own gaps: waveform In Place pairs among them.
