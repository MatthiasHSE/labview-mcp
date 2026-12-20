# Required subVI input in explicit pylabview validation

The public `lvai_validate_aixml` pylabview route makes a permissive scratch compose. For a known required DBL input without a wire it returns `errorCode: 0`, `validatedBy: "composer"` and a named warning. Raw `aixml2vi.py --validate` rejects the same input. The public result agrees with the current [backend documentation](aixml-backends.md). An opt-in path to the existing strict diagnostics would make that check available to callers who want it.

## Reproduce

Use the Windows v4.0.0 runtime with bundled Python 3.12.10 x64 and PowerShell. From [the replay directory](../experiments/repro-required-subvi-input/), set `$bin` to the installed release's `bin` folder. Choose a new writable output directory.

```powershell
$python = Join-Path $bin 'pylabview/python.exe'
& $python -B ./replay.py --runtime $bin --work './Required Input Replay'
```

The runner generates each synthetic callee from AIXML, then invokes raw compose, raw strict compose and the real public CLI with `backend: "pylabview"`. It hides LabVIEW for its subprocesses and saves the tool arguments, stdout, stderr, output VIs and a compact `matrix.json`. To replay a source-built main on the same runtime, also pass `--exe` with the built executable and `--composer` with that source tree's `scripts/aixml-pylabview` directory.

## Observations

The published v4.0.0 source `c36088a6832fff4801cb1fed998ddc777e3dc304` and stock main `87002b2678e5d44b5ac79b2b1f4b4420c04e7bd9` gave the same verdicts on December 20, 2026.

| Input control | Public tool error code | Raw strict exit / caller | Recorded native execution |
| --- | --- | --- | --- |
| Fully wired | 0 | 0 / written | Idle, results 25 and −4 |
| Required Left Operand empty | 0, named warning | 2 / absent | Broken, named Error List entry |
| Required Left Operand omitted | 0, named warning | 2 / absent | Broken, named Error List entry |
| Optional and recommended inputs omitted | 0 | 0 / written | Idle, results 30 and 7.25 |
| Same-type required sources swapped | 0 | 0 / written | Idle, results −9 and 7.5 |

The public process exited 0 in all five cases, with no caller output target. Permissive raw composition exited 0 and wrote the caller in all five cases. For the two disconnected cases, the offline diagnostic names `Call 'Evaluate Operands.vi': required input 'Left Operand' is not wired`.

For native review, open the caller from each case's `raw` directory alongside its sibling `Evaluate Operands.vi`. Use a clean error input and the input values below. The recorded native Error List identified the required Left Operand wire in both broken cases. Statics and native execution state accept the same-type swap, while the functional result changes.

| Vector | Left Operand | Right Operand | Optional Bias | Recommended Bias |
| --- | ---: | ---: | ---: | ---: |
| A | 20 | 3 | 2 | 6 |
| B | −1.25 | 4.5 | 0.75 | 1 |

The omitted optional and recommended pins use callee defaults of 4 and 9.
