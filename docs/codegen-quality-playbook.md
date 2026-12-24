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
| `Feedback Node` initializer made in the loop | misleading refusal | refusal names the repair | `claude/feedback-initializer-in-loop` |

What was already right is worth as much: no wrong value was found that the composer caused, on
either the direct or the edit route.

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
9. Gate, push, issue with seed, symptom, cause and branch.

## Next, by expected yield

1. **Applications, not data flow**: queues, notifiers, user events and event frames, with a scripted
   sequence of events and an expected trace. Most cold-build findings sit there.
2. **SubVI calls with typedefs and classes**: generate caller and callee together; the model already
   knows every value.
3. **The output types not yet in `result_type`**: string and path functions on arrays, waveform and
   complex maths. `nettypes.py` shows them as soon as the generator has the node.
4. **In-place structures, disable structures, variants**: extend the generator the same way.
5. **A nightly run** on a station with LabVIEW: new seeds each night, a failing seed is the report.
