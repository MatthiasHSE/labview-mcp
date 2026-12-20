# Pylabview string array defaults

Compose this AIXML with the pylabview backend, then export the resulting VI's front panel with the same backend.

~~~xml
<VI _name="String Array.vi" description="Saved string array default">
  <Control _name="Tags" type="array{string}" value="[&quot;&quot;]" outputs="value:4200.value" uid="4200"/>
  <Indicator _name="Tags Out" type="array{string}" value="[]" inputs="value:4200.value" uid="4201"/>
</VI>
~~~

Use `lvai_convert_aixml_to_vi` with `aiXmlFilePath`, `viPath`, `checkExecutable: false` and `backend: "pylabview"`. Use `lvai_convert_vi_to_aixml` with `viPath`, `aiXmlFilePath`, `refresh: true` and `backend: "pylabview"` on the generated VI. Recompose the exported AIXML to a different file.

The stock exporter emits `[]` for `Tags` and the recomposed VI has zero elements. The input VI's saved default bytes are `0000000100000000` (one element with zero string bytes). The candidate exports `[""]` and recomposition preserves all eight bytes. The empty-array control continues to export as `[]`.

In the Windows x64 v4.0.0 native check, independent ActiveX readback also detected differences for strings with quote boundaries and opening delimiters after stock export and recomposition. The same native runtime preserved all 15 observed cases after recomposition from candidate exports. Separately, offline comparison of the saved defaults found nine differences in 15 cases on upstream `87002b2678e5d44b5ac79b2b1f4b4420c04e7bd9` and zero with this reader change. The composer reported success in those runs.

The focused `PylabviewLiteralTests` cases exercise the saved front-panel default using the bundled Python runtime. Run them with `dotnet test tests/LabVIEWMCP.Tests --filter FullyQualifiedName~PylabviewLiteralTests` from a checkout with the documented pylabview setup.
