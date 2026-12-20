# Resident composer callee cache

The resident pylabview worker can reuse an outdated connector pane when a standalone callee is replaced at the same path with the same size and timestamp. The composer builds the caller from the cached pane. A full saved export can subsequently report the drift. [#227](https://github.com/Zuehlke/labview-mcp/issues/227) addressed the reader's full-link check.

## Reproduce

Use the Windows v4.0.0 runtime with bundled Python 3.12.10 x64. From [the replay directory](../experiments/repro-resident-callee-cache/), set `$bin` to the release's `bin` folder. Choose a new writable output directory for each command.

```powershell
$python = Join-Path $bin 'pylabview/python.exe'
& $python -B ./probe.py --runtime $bin --expect stock --out './Stock Replay' --atomic-control
# Set $scripts to this branch's scripts/aixml-pylabview directory.
& $python -B ./probe.py --runtime $bin --scripts $scripts --expect patched --out './Candidate Replay' --atomic-control
& $python -B ./extraction_race.py --runtime $bin --scripts $scripts --expect snapshot --out './Dispatch Race'
```

The test builds synthetic inputs, verifies the same size and nanosecond mtime and different bytes, then checks the resident worker against a fresh worker. The dispatch test replaces the file atomically at extraction time using a test hook. Each probe retains machine-readable results and saved readbacks.

## Offline evidence

On December 20, 2026, the v4.0.0 worker (`c36088a6832fff4801cb1fed998ddc777e3dc304`) and pinned stock main (`87002b2678e5d44b5ac79b2b1f4b4420c04e7bd9`) reproduced both cases. The candidate matched the fresh worker.

| Replacement | Stock resident | Candidate resident |
| --- | --- | --- |
| Output rename, 6,140 bytes | Accepted old label, refused new label, saved readback showed one drift site | Refused old label, accepted new label, saved readback matched fresh |
| Cluster field reorder, 10,060 bytes | Saved two stale call panes | Saved readback showed zero drift and matched fresh |
| Rename by atomic replacement | Same stale-label result | Same fresh-worker result |
| Atomic replacement at parser dispatch (test hook) | Refused original contract during replacement and after restoring original bytes | Parsed original snapshot, saw replacement on next call, matched fresh after restoration |

The unchanged cache-hit, ordinary timestamp change, missing callee, malformed callee and recovery controls also passed. The candidate keys callee extractions by path and content digest and parses the same sampled bytes on a miss. Warm calls read the source bytes. Prior instrumented medians added about 0.9 ms per lookup for the two small fixtures and 5.3 ms for a 1.25 MB fixture. The tests exercise offline composition and saved exports. Native execution, same-stat changes to an LLB container's extraction cache and concurrent in-place writes are outside this result.
