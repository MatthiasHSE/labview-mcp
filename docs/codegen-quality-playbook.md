# Making generated LabVIEW code right: plan and playbook

Written 2026-12-24 on v4.2.0, together with `experiments/semantic-oracle`.

## The lever

Three things can go wrong with a document, and they cost very different amounts:

| Failure | Who notices | Cost |
|---|---|---|
| refused by name | the agent, at once | one or more turns, or a needless detour through subVIs |
| written but broken | the agent, from `execState` | a debugging round on an error text that names the symptom |
| written, runs, wrong or fatal | nobody, or LabVIEW dies | the user's trust |

Bugs were found one at a time, by a user or a cold build hitting them. Known-good programs in bulk
find the same class of bug before anyone does, for about a minute per 160 programs. So: **measure in
bulk first, then fix the cause that explains the most findings.**

The first run shows why. Seven different refusals (`Index Array: a Boolean input`, `a concatenating
output needs an array`, `an integer case on a NumFloat64 wire` ...) had ONE cause: the result type of
a primitive came from the VI its part was cut from. Fixed one by one they are seven patches.

## Results of the first campaign

| Finding | Before | After | Branch |
|---|---|---|---|
| wires held for the wrong type, primitives of the first 394 programs | 5.6 % | 0 in a 24 079-wire sample | `claude/primitive-output-types` |
| documents of ordinary data flow refused | 18 of 159 | 0 of 149 (a prefix of the same seeds) | same |
| a double at an integer case | refused; with a naive fix LabVIEW died | runs, rounds as LabVIEW does | same |
| `Index & Bundle Cluster Array` | 2 or 3 inputs; not re-composable once read | any number, both routes | `claude/index-bundle-cluster-array` |
| `Feedback Node` initializer made in the loop | misleading refusal | refusal names the repair; since 2026-12-25 it composes, because LabVIEW allows it | `claude/feedback-delay` |

What was already right is worth as much: no wrong value was found that the composer caused, on
either the direct or the edit route.

## Results of the second campaign

173 operations in eight topic files (`ops_*.py`), written in parallel, one helper and one worktree per
topic; plus NI's shipping examples read, composed again and run.

| Measured | Result |
|---|---|
| all topics mixed, before the fixes were joined | 5 of 88 documents refused, 66 of 1647 wires suspect |
| all topics mixed, all fixes, seeds 174000+, direct route | 54 composed, 0 refused, 1071 values, 0 wrong |
| the same programs exported and composed again | 1071 values, 0 wrong |
| every operation fed with sub-arrays where it takes an array | 163 programs, 5982 values, 0 wrong |
| NI's shipping examples (1607), read and composed again, before | 1289 composed, 729 of them unchanged in a second export |
| the same, after | at least 1377 composed, at least 959 unchanged, none worse; 75 refused before were not tried again |
| four mixed runs on the merged state (seeds from 192000, 193000, 195000 and 196000) | 6905 values, 0 wrong |
| the first of them exported and composed again | 1768 values, 0 wrong |
| 525 VIs of NI's DQMH examples, read and composed again, before and after the DQMH fixes | composed 486, then 511; unchanged 255, then 468 |
| one of these modules, composed again and driven by a caller | same trace as the original |

What it found, by weight:

- **VIs that ended LabVIEW on load:** a case frame outside an enum's items or the selector's type; an
  output's name written as an input, so two wires met on one terminal; a map node without its map.
- **Wrong in silence:** `10i` composed as `1 + 0i`; the frame of an enum item named `Default` became
  the default frame; hexadecimal numbers held as int32.
- **Legal and refused:** 148 primitives the reader could not name, conditions on concatenating
  tunnels, sub-arrays in In Place pairs, stacked registers without a type hint.

Two lessons. A crash is found by loading ONE program alone in a fresh LabVIEW, then by removing half
of it at a time; NI's report names the object by uid (`LVInternalReports\...\lvlog*.txt`). And a new
refusal is itself a suspect: the first version of the two-wire guard refused a correct Feedback Node,
which only the existing tests showed.

## Results of the third campaign (2026-12-25)

| Measured | Result |
|---|---|
| NI's shipping examples (1607) on ONE state, `9228623e` | 1431 composed, 1111 unchanged in a second export |
| the same on `850480c1` | 1460 composed, 1378 unchanged; 1457 copies load executable, 3 broken |
| 525 VIs of NI's DQMH examples | 520 composed, 515 unchanged, all 520 load executable (loaded, not run) |
| five fresh mixed sets, four of them on the edit route (seeds 199500 to 199999) | 8363 values, 0 wrong |

The row "at least 1377" above was put together from partial passes; these are single ones.

- **Random programs find nothing new in the operations they cover.** The faults of this campaign came
  from NI's own code: a Feedback Node's delay, typedefs of `vi.lib` (75 links in 56 examples), names
  with a bracket, the concatenate mode of Build Array.
- **A second export cannot show what the reader drops**, because both sides are read the same way.
  Compare with the file, or with what LabVIEW answers.
- **A fix can break what loaded before.** Keeping polymorphic calls polymorphic broke two examples
  whose round trip looked better. Load the copies after every such change.
- **A green topic branch can still lack a helper** that lives in another branch:
  `undefined_names.py` finds it without running anything.
- **LabVIEW's log stops after 100 entries.** An absent note proves something only in a fresh session.

## An agent's first drafts (2026-12-25)

48 tasks described in words (`experiments/semantic-oracle/agent_tasks.py`), each drafted once by a Sonnet agent from the
served documentation, with nothing built or checked; then built and run with two input sets against a reference in Python.

| 24 tasks each | upstream `0d012f2e` | with the fixes, first try | with the fixes, now |
|---|---|---|---|
| computations, texts, arrays | 24 right | 24 | 24 |
| queues, events, files, maps, references, JSON ... | 23 right, 1 refused | 22 right, 1 refused, 1 broken | 24 |

- **For new VIs of this size the fixes change almost nothing**: the drafts were right before. Their effect is on VIs that
  are read, changed and composed again.
- **The set found a regression of ours the 5877 tests and the random programs had not**: a polymorphic call with
  `adapt="true"` and no wire that tells the instances apart. Run it after every change to calls.
- The one refusal was the short form of `<FixedConst>`, which the server did not complete.
- Limits: clear descriptions, small VIs, one draft per task, one model.

## Edits of existing VIs (2026-12-25)

23 changes described in words on NI's shipping examples (`experiments/semantic-oracle/edit_tasks.py`): exported, the AIXML
changed, composed at the original's own place, run with 41 input sets. The untouched original's answers are the reference for
everything the change does not name.

| 23 edits | upstream `0d012f2e` | with the fixes |
|---|---|---|
| change right and the rest as it was | 19 | 23 |
| refused, the export without any edit as well | 4 | 0 |
| broken, or a wrong value | 0 | 0 |

- **The values survive an edit; what a developer SEES partly does not.** `edit_run.py losses` reads that in the file: tab
  controls come back as a plain enum, free text on the panel and the names of nodes are gone, the icon is a default one
  (`lvai_generate_vi` puts it back, not measured here).
- **The control has to be run every time**: five falsified edits must be noticed (`--as wrong`). When three of them came
  out right, LabVIEW was running the code of the file before (`docs/pylabview-stale-compiled-code.md`).
- Limits: the edits are written by hand, so an agent's skill is not in the numbers; the script route only, without layout
  and panel clean-up; waveforms, maps and variants cannot be read over ActiveX; no VI that waits for a user.

## Playbook for one finding

1. **Reproduce** from the seed, on the UNCHANGED composer (`compose.py --scripts <base>`).
2. **Whose fault?** Ask LabVIEW, not the model. If LabVIEW disallows it (Negate on an unsigned
   wire), correct the generator.
3. **Find the cause, not the node.** Trace the refused net to the node that made it; group all
   findings by that. `nettypes.py` does it without LabVIEW.
4. **Measure LabVIEW's rule** over the whole domain when it is a table (`coercion.py`), instead of
   remembering it.
5. **Fix on a branch from `upstream/main`**, one topic each.
6. **Regression test with a negative control**: run the new test against the old composer
   (`LABVIEWMCP_AIXML_COMPOSER=<base>\scripts\aixml-pylabview`). It must FAIL there. Three tests of the
   first draft passed on both and proved nothing.
7. **A lifted refusal is the dangerous kind of fix.** It lets documents through that nobody has
   loaded. Rerun the WIDE set in LabVIEW, not only the case that prompted it: the unit tests and the
   whole gate were green on the version that aborted LabVIEW.
8. **Old against new on NI's own VIs**: compose exports from the cache with both; the sets of refused
   documents must match, or differ only by what was fixed. `-LoadOnly` for the execution state.
9. For a branch cut out of a larger state: `undefined_names.py` over its tip, then its tests.
10. Gate, push, issue with seed, symptom, cause and branch.

## Next, by expected yield

1. **What an edit loses in silence**: attributes nobody reads, typedefs in an `.llb`, array typedefs.
2. **An AGENT's changes to existing VIs**: the tasks of `edit_tasks.py`, drafted by a model instead of by hand.
3. **Classes and dynamic dispatch**: scope, interfaces, object fields; begun in `ops_classes.py`.
4. **DQMH and Actor Framework message flow**, with a scripted sequence and an expected trace.
5. **A nightly run** on a station with LabVIEW: new seeds each night, a failing seed is the report.
