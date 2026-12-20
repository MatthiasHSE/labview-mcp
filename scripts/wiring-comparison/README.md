# Verify a caller with an array and a native typedef

This experiment generates a loose caller for one existing public library member
in a disposable copy of a LabVIEW project. It uses the build-contract planner,
the pylabview composer, and native VI Scripting. The script does not add an MCP
tool or change the server.

The prototype supports one fixed six-terminal profile with connector pane 4815,
one root-level call and same-name wires. The callee uses a one-dimensional DBL
array, a kind-1 settings typedef with four DBL fields, an I32 result, and LabVIEW
error clusters. The exact labels and slots are in the example build contract.
Arbitrary profiles, multiple calls and diagram layout are outside this experiment.

## Run

Use Windows, Python 3.10 or later with the standard library, LabVIEW 2026 with
ActiveX and VI Scripting, and LabVIEW MCP v4.0.0. Hold sole control of native
LabVIEW operations during the run. Supply a disposable seed project with the
public member and its bound .ctl. Keep the project's declared members and
dependencies within the seed directory. Choose a new output directory outside
the seed, with an existing parent directory.

~~~powershell
& $python -B scripts/wiring-comparison/run-codegen-delivery.py `
  --mcp $mcpExe --version 4.0.0 --mode typed `
  --project $seedProject --contract $buildContract --binding $binding `
  --cases $caseFile --builder contract-wiring --output $newOutput
~~~

The .lvproj, owner .lvlib, .ctl and declared existing VIs are copied. The build
contract declares the fresh caller and the callee under the same builder.
Use the fields in the supplied example contract. The binding sidecar supplies the exact local typedef and one scaffold default per terminal.

### Synthetic ordering fixture

The [example](example/) contains an authored callee AIXML, its build contract,
binding sidecar and five cases. The callee adds the settings offset, sorts the
samples, counts them and returns the input error cluster unchanged. The output
labels are inherited from the fixed prototype profile.

To prepare the seed, create an isolated project and public library at the paths
in the contract. Create the kind-1 .ctl from the contract's Settings type using
`lvai_create_typedef`. Compose the AIXML with `lvai_convert_aixml_to_vi`, then
register the resulting VI with the library using `lvai_add_to_library`. Bind
`settings` to the exact .ctl on the saved callee in that project. Verify the
saved .ctl link before using the seed. The build-contract root is rebased to
the new output copy at delivery time. Generated LabVIEW binaries are local.

## Acceptance

The script composes the caller scaffold and two helpers offline. It activates
the exact copied project, places the declared library member, binds the caller
control and connects each named terminal. After saving and reopening it checks
both typedef paths and kind, all six wires, coercion, saved connector panes, the
qualified call link and both executable states. Finally, it compares the typed
readback and observed results against every case on both VIs.

The output contains the saved caller and diagram PNG, exact requests and raw
tool logs. `accepted.json` is written after the copied project closes and
hash checks confirm the seed and dependencies. A failed stage leaves evidence.
Inspect LabVIEW and reconcile the exact project after a timeout before
starting again with a fresh output directory.

Run the offline checks from this directory with a standard Python installation.

~~~powershell
python -B -m unittest -v test_native_wiring
~~~

## Native verification

### MCP v4.0.0 on LabVIEW 2026 64-bit

On 2026-12-20, both disposable projects passed on LabVIEW MCP v4.0.0
(`c36088a6`), pylabview and LabVIEW 2026 64-bit (26.3.1f1) on Windows.

| Synthetic project | Through generated caller | Direct library member |
| --- | ---: | ---: |
| Offset, sort and count | 5/5 | 5/5 |
| Affine scaling and range count | 6/6 | 6/6 |

Both callers reopened with six verified wires and the same kind-1 .ctl as
their callee. The settings wire had no coercion dot. All four saved VIs were
executable and had empty linker-error readbacks.

On the ordering caller, LabVIEW's Get Errors still returned 1026.
`lvai_exec_state` reported `execState: 1`, `errors: []` and
`errorsRead: false`. Its `errorsDerivedBecause` field recorded 1026 and
explained that the empty result was derived from the executable state.
The other three VIs returned empty Error Lists with `errorsRead: true`.

[Upstream follow-up for the 64-bit retest](https://github.com/Zuehlke/labview-mcp/issues/261#issuecomment-7887888665)

### Typedef default preservation on MCP v4.0.0

Using the ordering fixture on the same 64-bit LabVIEW release, set
`defaults.settings` in the binding sidecar to `[2.5,23.75,-19,101]`.
The saved library member had `[0,0,0,0]` as its own settings default.

| Caller stage | Saved settings value | Typedef link |
| --- | --- | --- |
| Before binding | `[2.5,23.75,-19,101]` | Plain cluster |
| After binding and saving | `[2.5,23.75,-19,101]` | Linked |
| After closing and reopening | `[2.5,23.75,-19,101]` | Same kind-1 .ctl |

Read the control's `value` from a fresh `lvai_convert_vi_to_aixml` export
at each stage. All three exports were uncached and preceded any test input
writes. After reopening, the exact caller .ctl path and all six wires
were verified. Five follow-up cases passed through the caller and five
passed directly on the library member.

### MCP v3.9.6 baseline

Verified against upstream base `3cf96054` with LabVIEW MCP v3.9.6,
the pylabview backend, and LabVIEW 2026 64-bit (26.3.1f1) on Windows.

| Synthetic project | Through generated caller | Direct library member | CLI wall time |
| --- | ---: | ---: | ---: |
| Offset, sort and count | 5/5 | 5/5 | 51.2 s |
| Affine scaling and range count | 6/6 | 6/6 | 50.8 s |

The cases cover empty arrays, fractional values, duplicate samples, inclusive
limits, and full error or warning propagation, including punctuation and
path separators in the error source. Both saved callers reopened with one
exact qualified library call, six verified wires, and the same kind-1 .ctl
on caller and callee without a settings coercion dot. All four saved VIs
were executable with empty linker-error readbacks. The ordering caller's
separate Error List retrieval returned 1026. Both projects closed with no
project rewrite, and the copied dependency and seed hashes matched.

Three offline tests passed, including emitter checks that Case tunnel IDs
start at 1 and match the declarations of the enclosing structure. Visual
review showed overlapping return routes. The experiment leaves the diagrams
as generated.
