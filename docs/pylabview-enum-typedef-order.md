# Pylabview enum typedef item order

1. Save a U16 enum typedef with items `Disabled, Record, Replay` in that order. Save a caller VI using it on a wired input and output, with defaults `Replay` (ordinal 2) and `Record` (ordinal 1), respectively.
2. With the caller closed, edit the typedef at the same path to `Disabled, Replay, Record` and save it. Keep the saved caller bytes.
3. In a new process, set `LABVIEWMCP_FULL_LINK_CHECK=1`. Export with `lvai_convert_vi_to_aixml`, `backend: "pylabview"` and `refresh: true`. Compare with the order reported by `lvai_describe_ctl`. Contract verification with `lvai_check_build_contract`, `mode: "verify"` and `backend: "pylabview"` can also check the caller against each item order.

| Offline observation on Windows x64 | Stock v4.0.0 | Candidate |
| --- | --- | --- |
| Exported enum order | Disabled, Record, Replay | Disabled, Replay, Record |
| Exported input and output defaults | 2 and 1 | 1 and 2 |
| Drift reported | No | Yes |
| Contract for saved order | Matches | Differs |
| Contract for current order | Differs | Matches |

The candidate preserves the existing selected names when they are present in both orders. A same-count rename still uses the existing ordinal fallback if the previous name is absent.

A separate native v4.0.0 probe wired the enum result to a U16 indicator and a formatted string indicator. With the modified control checked, the two indicators reported ordinal `1` and `Replay`. MCP reported `Record` on stock and `Replay` with the candidate. The error cluster was clear. This runtime observation is separate from the offline export and contract checks.

In the by-date path, a control older than the caller can be skipped. In the native probe the candidate still returned `Record` when that happened. The full check read the same older control and returned `Replay`. Issue [#226](https://github.com/Zuehlke/labview-mcp/issues/226) covers resolution of a moved control. Here the control was found at the saved path and read in a cold worker.

The synthetic regression can be run from the checkout with the provisioned Windows interpreter, using `tools/pylabview/runtime/python.exe -I -B tests/pylabview/test_enum_shape.py`. If using the bundled interpreter from a release installation instead, run the same test path with that interpreter. The test compares same-count reorders and renames at the top level and in a cluster, with controls for matching order, changed count, and unrelated child text.
