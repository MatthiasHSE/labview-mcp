# Empty cluster-array readback via ActiveX

On 2026-12-20, LabVIEW MCP v4.0.0 (`c36088a6`) with LabVIEW 2026 64-bit returned an empty array of clusters as the JSON string `"[]"` through the pylabview backend. The standalone fixture wires the same empty constant to the `Records` indicator and to LabVIEW's Array Size primitive. Its remaining outputs include an empty DBL array and a populated cluster array.

## Reproduce with LabVIEW

From a scratch copy of the [source packet](../experiments/reproducers/empty-record-array-readback), set `$releaseBin` to the absolute path to the release's `bin` directory. Run in PowerShell with LabVIEW 2026 64-bit available for ActiveX. The VI has no subVIs, project or custom typedef dependencies.

```powershell
$python = Join-Path $releaseBin 'pylabview/python.exe'
$exe = Join-Path $releaseBin 'LabVIEWMCP.exe'
& $python -B "$releaseBin/scripts/aixml-pylabview/aixml2vi.py" 'Empty Record Arrays.xml' 'Empty Record Arrays.vi'
& $exe --call lvai_run_vi_and_read_values --args ./Single.args.json
& $exe --call lvai_run_vi_and_read_values --args ./Batch.args.json
```

| Indicator | Single `value` | Compact batch `value` | Single `xml` |
| --- | --- | --- | --- |
| Records | `"[]"` | `"[]"` | `null` |
| Numbers | `[]` | `[]` | Array, `Dimsize=0`, with DBL element template |
| One Record | `[{"ID":17,"Reading":2.5}]` | `[{"ID":17,"Reading":2.5}]` | Array, `Dimsize=1`, with one cluster |
| Record Count | `0` | `0` | I32, `Val=0` |

Both runs reported a clean error cluster. The detailed `Records` entry reported type `array{cluster{int32.ID,double.Reading}}`, `literal: "[]"` and `problem: null`.

The bridge's reconstructed XML is missing in this case. A zero-dimension LabVIEW XML array can include a type template while still having zero rows. The fixture uses Array Size to measure the row count.

## Isolate the stock codec without LabVIEW

In the same scratch directory, set `$checkout` to a repository with the stock commits available. The project requires the .NET 8 SDK and uses only framework references.

```powershell
$pin = '87002b2678e5d44b5ac79b2b1f4b4420c04e7bd9'
git -C $checkout show "${pin}:src/LabVIEWMCP/Infra/ComValues.cs" | Set-Content -Encoding utf8 ComValues.cs
git -C $checkout show "${pin}:src/LabVIEWMCP/Infra/LvNativeValue.cs" | Set-Content -Encoding utf8 LvNativeValue.cs
dotnet build Witness.csproj --configfile NuGet.Config
dotnet ./bin/Debug/net8.0/Witness.dll
```

This harness supplies synthetic COM-shaped values to the stock formatter and decoder, reproduces the detailed value projection with XML enabled and disabled, and checks an ordinary string containing `[]`. It also confirms that the decoder accepts a zero-dimension array template when XML exists. The native CLI run above separately covers actual marshalling and compact batch output.

For this rank-one array, the stock formatter requests an element template by passing null to the cluster formatter, which requires an array of fields. `RunTools` falls back to the formatted literal, and `RunBatch` carries the resulting string through. Those four source files are byte-identical between v4.0.0 and the pinned main revision. The native results above are from v4.0.0.

A proposed regression assertion is a JSON array with length zero in both readback modes when the type is a known array of clusters and the read succeeds. Preserve the AIXML `literal: "[]"` and assert that a string control containing those characters still returns a JSON string.
