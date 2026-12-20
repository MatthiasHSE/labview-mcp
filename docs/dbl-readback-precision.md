# DBL precision in structured ActiveX readback

In LabVIEW MCP v4.0.0 (`c36088a6`), two adjacent binary64 values produce the same structured JSON number and formatted XML text through the pylabview backend. The test VI directly echoes its DBL input and independently compares it to a DBL limit of 1. Measured on 2026-12-20 with LabVIEW 2026 64-bit over ActiveX:

| Sample | Binary64 word from the single-call literal | VI's `Below Limit?` | Single `literal` | Single XML `Val` | Single and batch JSON number |
| --- | --- | --- | --- | --- | --- |
| 0.9999999999999999 | `0x3fefffffffffffff` | true | `0.9999999999999999` | `1.00000000000000` | `1` |
| 1 | `0x3ff0000000000000` | false | `1` | `1.00000000000000` | `1` |

## Reproduce with LabVIEW

From a scratch copy of the [source packet](../experiments/reproducers/dbl-readback-precision), set `$releaseBin` to the absolute path to the v4.0.0 release's `bin` directory. Run in PowerShell with LabVIEW 2026 64-bit available for ActiveX. The VI has no subVIs, project or typedef dependencies.

```powershell
$python = Join-Path $releaseBin 'pylabview/python.exe'
$exe = Join-Path $releaseBin 'LabVIEWMCP.exe'
& $python -B "$releaseBin/scripts/aixml-pylabview/aixml2vi.py" 'Echo DBL at Limit.xml' 'Echo DBL at Limit.vi'
& $exe --call lvai_run_vi_and_read_values --args ./Batch.args.json
& $exe --call lvai_run_vi_and_read_values --args ./Predecessor.args.json
& $exe --call lvai_run_vi_and_read_values --args ./Limit.args.json
```

The compact batch returns both runs as numbers under `runs[*].values.Echo`. The two single calls request XML and return the structured number, AIXML literal and reconstructed XML under `values.Echo`.

## Isolate the stock codec without LabVIEW

In the same scratch directory, set `$checkout` to a repository with the stock commits available. The project requires the .NET 8 SDK and uses only framework references.

```powershell
$pin = '87002b2678e5d44b5ac79b2b1f4b4420c04e7bd9'
git -C $checkout show "${pin}:src/LabVIEWMCP/Infra/ComValues.cs" | Set-Content -Encoding utf8 ComValues.cs
git -C $checkout show "${pin}:src/LabVIEWMCP/Infra/LvNativeValue.cs" | Set-Content -Encoding utf8 LvNativeValue.cs
dotnet build Witness.csproj --configfile NuGet.Config
dotnet ./bin/Debug/net8.0/Witness.dll
```

The harness checks the exact literal, both binary64 words, the fixed-14 XML formatting and the resulting JSON number with XML enabled and disabled. As a control, the same decoder preserves the predecessor when given an XML `Val` with its round-trip decimal. The native run separately demonstrates the comparison inside LabVIEW and the compact batch response.

[The backend guide](aixml-backends.md) describes the formatting contract for DBL XML text. For these near-limit values, `ComValues.ToLabviewXml` rounds the DBL text and `LvNativeValue.Fill` decodes that text into the structured number. `RunTools` exposes the separate round-trip literal and `RunBatch` omits it from a successful compact entry. These four files are byte-identical between v4.0.0 and main commit `87002b2678e5d44b5ac79b2b1f4b4420c04e7bd9`.

Documenting the precision of the compact structured number would help callers choose a readback mode. A separate exact transport option with the established XML formatting preserved is a maintainer decision. This witness covers finite DBLs near 1 on the ActiveX route.
