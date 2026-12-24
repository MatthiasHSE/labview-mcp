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
| `corpus.py pick\|pass\|rank\|load\|broken` | the EDIT route on NI's shipping examples: read, compose in place, read back; refusals ranked, silent changes listed, copies broken where the original runs | `load` + `run.ps1 -LoadOnly` |

Run the Python scripts with the bundled interpreter (`bin/pylabview/python.exe -B`). 160 programs take
about a minute end to end. A program is reproducible from its seed.

**`run.ps1` can kill LabVIEW** - that is a finding, not an accident. Use a LabVIEW with nothing
unsaved in it. `last.txt` names the last program tried; the one that died is the first with an
`error` state in `actual.json`, and NI's log names it. Foreign VIs: `-LoadOnly`, never run them.

**A difference is a suspect, not a verdict.** Of the first ones most were the model's: `exp(-1e6)` is
0, a locale writes `0,5`, an array of 2D arrays is no LabVIEW type. Settle it in LabVIEW first.

Not modelled: subVI calls, events, queues, files, references, typedefs, classes, disable and in-place
structures, waveforms, variants, complex and extended numbers, NaN to integer, single with a
32- or 64-bit integer.
