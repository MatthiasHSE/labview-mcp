"""Exercise an atomic replacement between cache lookup and parser dispatch."""

import argparse
import os
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from probe import (HERE, Worker, canonical, check, compose, equal_size_pair, full_export,
                   named_scenario, sanitize, sha, write_json)


def run(runtime, scripts, root, expect):
    root.mkdir()
    fixtures = root / "Fixture Inputs"
    fixtures.mkdir()
    spec = named_scenario("rename")
    original, donor = equal_size_pair(runtime, scripts, fixtures, spec)
    case = root / "Case"
    case.mkdir()
    live = case / spec["leaf"]
    staged = case / "Prepared Replacement.vi"
    source = case / spec["caller"]
    shutil.copyfile(spec["source"], source)
    shutil.copyfile(original, live)
    shutil.copyfile(donor, staged)
    before = live.stat()
    os.utime(staged, ns=(before.st_atime_ns, before.st_mtime_ns))
    evidence = {"expect": expect, "original_sha256": sha(original), "replacement_sha256": sha(donor),
                "equal_size": before.st_size, "equal_mtime_ns": before.st_mtime_ns}

    def old_contract(worker, label, want):
        target = case / f"{label}.vi"
        answer = compose(worker, source, target, pane=spec["pane"])
        diagnostic = sanitize(answer["stderr"], (root, runtime, scripts))
        evidence[label] = {"exit": answer["exit"], "diagnostic": diagnostic}
        check(answer["exit"] == want and target.is_file() == (want == 0),
              f"{label}: expected {want}, got {answer}")
        if want:
            check("has no output 'Result'" in diagnostic, diagnostic)
        return target

    with Worker(runtime, scripts, case / "Instrumented Worker") as worker:
        check(worker.call()["exit"] == 0, "Warm worker failed.")
        hook = worker.call(HERE / "replace_at_extract.py", live, staged)
        check(hook["exit"] == 0, f"Could not install test hook: {hook}")
        old_contract(worker, "During Replacement", 0 if expect == "snapshot" else 2)
        check(sha(live) == evidence["replacement_sha256"] and not staged.exists()
              and live.stat().st_mtime_ns == before.st_mtime_ns, "Hook did not publish the same-stat replacement.")
        old_contract(worker, "Next Request With Replacement", 2)
        shutil.copyfile(original, live)
        os.utime(live, ns=(before.st_atime_ns, before.st_mtime_ns))
        restored = old_contract(worker, "After Reverting Original", 0 if expect == "snapshot" else 2)
        if expect == "snapshot":
            read, _ = full_export(worker, restored, case / "Restored.xml")
            evidence["restored_export"] = canonical(read, normalize_caller_name=True)
    with Worker(runtime, scripts, case / "Fresh Worker") as worker:
        fresh = old_contract(worker, "Fresh Restored Original", 0)
        read, _ = full_export(worker, fresh, case / "Fresh Restored.xml")
        evidence["fresh_export"] = canonical(read, normalize_caller_name=True)
    if expect == "snapshot":
        check(evidence["restored_export"] == evidence["fresh_export"], "Reverted exports differ.")
    write_json(root / "race.json", evidence)
    print(f"{expect}: verified deterministic replacement during extraction and recovery controls.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--scripts", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--expect", choices=("snapshot", "reopens"), required=True)
    args = parser.parse_args()
    run(args.runtime.resolve(strict=True), args.scripts.resolve(strict=True), args.out.resolve(), args.expect)


if __name__ == "__main__":
    main()
