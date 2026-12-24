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
| `run.ps1 -Dir <dir> [-LoadOnly]` | runs each once over ActiveX, `actual.json` | yes |
| `compare.py <dir>` | broken VIs, and the FIRST wrong value of each program by the node that made it | no |
| `coercion.py <dir> [--report]` | LabVIEW's coercion table for every pair of numeric types | yes |

Run the Python scripts with the bundled interpreter (`bin/pylabview/python.exe -B`). 160 programs take
about a minute end to end. A program is reproducible from its seed.

**`run.ps1` can kill LabVIEW** - that is a finding, not an accident. Use a LabVIEW with nothing
unsaved in it. `last.txt` names the last program tried; the one that died is the first with an
`error` state in `actual.json`, and NI's log names it. Foreign VIs: `-LoadOnly`, never run them.

**A difference is a suspect, not a verdict.** Of the first ones most were the model's: `exp(-1e6)` is
0, a locale writes `0,5`, an array of 2D arrays is no LabVIEW type. Settle it in LabVIEW first.

`ops_subvi.py`: programs of several VIs. A callee is `c<height>_s<seed>_<n>.xml` (random pane on 4833,
callees calling callees, functional globals on uninitialised registers and Feedback Nodes), a typedef
`t_s<seed>_<n>.xml`; `compose.py` builds typedefs, then callees from the leaves up, then the programs.
Generate into a FRESH directory, a stale callee is a false refusal. Not modelled there: class or refnum
arguments, reentrancy, an error other than none, strict, nested or library typedefs, a number into an
enum terminal, malleable VIs. A callee's terminals all stand on its top-level diagram.

Not modelled: events, queues, files, references, classes, disable and in-place
structures, waveforms, variants, complex and extended numbers, NaN to integer, single with a
32- or 64-bit integer.
