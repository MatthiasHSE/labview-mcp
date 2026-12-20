"""Replay both same-stat callee replacements through the real composer worker."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET


HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
NOTICE = re.compile(r'<\?lvmcp subvi .*?status="(?:drift|unresolved)".*?\?>')


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


class Worker:
    """JSON-line client for the release's unmodified worker.py."""

    def __init__(self, runtime, scripts, work):
        self.work = work
        self.scripts = scripts
        work.mkdir()
        self.stderr = (work / "worker.stderr.log").open("wb")
        env = {key: value for key, value in os.environ.items()
               if not key.upper().startswith(("LABVIEWMCP_", "AIXML2VI_", "PYTHON"))
               and key.upper() != "LABVIEW_ROOT"}
        env.update(TEMP=str(work), TMP=str(work), LABVIEWMCP_CACHE_DIR=str(work / "cache"),
                   LABVIEWMCP_HIDE_LABVIEW="1", LABVIEWMCP_TARGET_BITNESS="64")
        try:
            self.process = subprocess.Popen(
                [str(runtime / "pylabview" / "python.exe"), "-B", "-X", "utf8",
                 "-X", f"pycache_prefix={work / 'bytecode'}", str(scripts / "worker.py")],
                cwd=work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=self.stderr, text=True, encoding="utf-8",
            )
        except BaseException:
            self.stderr.close()
            raise
        self.answers = queue.Queue()
        self.thread = threading.Thread(target=self.read, daemon=True)
        self.thread.start()
        self.request_id = 0

    def read(self):
        try:
            with self.process.stdout:
                for line in self.process.stdout:
                    self.answers.put(line)
        finally:
            self.answers.put(None)

    def call(self, script=None, *argv):
        self.request_id += 1
        request = {"id": self.request_id, "cwd": str(self.work), "shares": []}
        if script is None:
            request["warm"] = True
        else:
            request.update(script=str(self.scripts / script), argv=list(map(str, argv)))
        started = time.perf_counter()
        self.process.stdin.write(json.dumps(request) + "\n")
        self.process.stdin.flush()
        try:
            line = self.answers.get(timeout=130)
        except queue.Empty as exc:
            self.process.kill()
            raise RuntimeError(f"Worker timed out for {script}") from exc
        check(line is not None, f"Worker stopped. See {self.stderr.name}")
        reply = json.loads(line)
        check(reply.get("id") == self.request_id and not reply.get("recycle") and not reply.get("stale"),
              f"Invalid or retired worker response: {reply}")
        return dict(reply, wall_ms=(time.perf_counter() - started) * 1000)

    def __enter__(self):
        return self

    def __exit__(self, *_exception):
        try:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=10)
            self.thread.join(timeout=10)
        finally:
            self.stderr.close()


def compose(worker, source, out, *, pane):
    options = ["--lv-version", 26, "--default-pane", pane] if pane else []
    return worker.call("aixml2vi.py", *options, source, out)


def full_export(worker, vi, out):
    reply = worker.call("vi2aixml.py", "--full-link-check", vi, out)
    check(reply["exit"] == 0 and out.is_file(), f"Saved readback failed: {reply}")
    return out.read_text(encoding="utf-8"), reply


def canonical(text, *, normalize_caller_name=False):
    if normalize_caller_name:
        text = re.sub(r'(<VI\b[^>]*\b_name=")[^"]*"' , r'\g<1>Probe Caller.vi"', text, count=1)
    return hashlib.sha256(ET.canonicalize(text, strip_text=True).encode()).hexdigest()


def cache_counts(worker):
    reply = worker.call(HERE / "cache_counts.py")
    check(reply["exit"] == 0, f"Cache diagnostic failed: {reply}")
    return json.loads(reply["stdout"])


def sanitize(text, roots):
    for root in sorted(map(str, roots), key=len, reverse=True):
        text = text.replace(root, "<scratch>").replace(root.replace("\\", "/"), "<scratch>")
    return text


def saved_facts(text):
    return {"canonical_sha256": canonical(text, normalize_caller_name=True),
            "link_trailer": next((line for line in text.splitlines()
                                  if line.startswith("<?lvmcp linkcheck ")), None),
            "drift": NOTICE.findall(text)}


def named_scenario(kind):
    if kind == "rename":
        return {"leaf": "Reading Core.vi", "caller": "Filter Reading.xml", "pane": 4833,
                "original": FIXTURES / "Rename Leaf.xml", "source": FIXTURES / "Rename Caller.xml",
                "old": b'_name="Result"', "new": b'_name="Output00"', "count": 1}
    return {"leaf": "Update Range Monitor.vi", "caller": "Run Range Monitor Pair.xml", "pane": None,
            "original": FIXTURES / "Cluster Leaf.xml", "source": FIXTURES / "Cluster Caller.xml",
            "old": b"cluster{int32.Count,int32.Current,int32.Longest}",
            "new": b"cluster{int32.Count,int32.Longest,int32.Current}", "count": 2}


def equal_size_pair(runtime, scripts, base, spec):
    originals, replacements = base / "Original", base / "Replacement"
    originals.mkdir()
    replacements.mkdir()
    old, new = originals / spec["leaf"], replacements / spec["leaf"]
    original = spec["original"].read_bytes()
    check(original.count(spec["old"]) == spec["count"], "Fixture mutation is ambiguous.")
    modified = original.replace(spec["old"], spec["new"])
    with Worker(runtime, scripts, base / "Fixture Worker") as worker:
        for folder, data, output in ((originals, original, old), (replacements, modified, new)):
            source = folder / "Leaf.xml"
            source.write_bytes(data)
            reply = compose(worker, source, output, pane=spec["pane"])
            check(reply["exit"] == 0, f"Failed to generate fixture: {reply}")
        if old.stat().st_size != new.stat().st_size:
            # Compression can vary between compatible bundles. Change descriptive text only.
            for index in range(80):
                text = modified.replace(b'description="', f'description="Variant {index} '.encode(), 1)
                source.write_bytes(text)
                reply = compose(worker, source, new, pane=spec["pane"])
                check(reply["exit"] == 0, f"Failed to generate equal-size variant: {reply}")
                if old.stat().st_size == new.stat().st_size:
                    break
    check(old.stat().st_size == new.stat().st_size and sha(old) != sha(new),
          f"Expected distinct generated files of equal size, got {old.stat().st_size} and {new.stat().st_size}.")
    return old, new


def scenario(runtime, scripts, root, kind, expected, *, atomic=False):
    root.mkdir()
    spec = named_scenario(kind)
    base = root
    fixtures = base / "Fixture Inputs"
    fixtures.mkdir()
    old, donor = equal_size_pair(runtime, scripts, fixtures, spec)
    root = base / "Case"
    root.mkdir()
    callee = root / spec["leaf"]
    shutil.copyfile(old, callee)
    original_hash, donor_hash = sha(callee), sha(donor)
    caller = root / spec["caller"]
    shutil.copyfile(spec["source"], caller)
    amended = root / "Updated Caller.xml"
    amended.write_bytes(caller.read_bytes().replace(b"Result:4211.result", b"Output00:4211.result"))
    records = {}

    def generate(label, worker, src=caller, *, want=0):
        name = root / f"{label}.vi"
        response = compose(worker, src, name, pane=spec["pane"])
        records[label] = {"exit": response["exit"], "wall_ms": response["wall_ms"],
                          "diagnostic": sanitize(response["stderr"], (root, runtime, scripts))}
        check(response["exit"] == want and name.is_file() == (want == 0),
              f"{label}: expected exit {want} and corresponding artifact state, got {response}")
        return name

    def export(label, worker, vi):
        text, response = full_export(worker, vi, root / f"{label}.xml")
        facts = saved_facts(text)
        facts["wall_ms"] = response["wall_ms"]
        records[label] = facts
        return facts

    with Worker(runtime, scripts, root / "Resident") as resident:
        check(resident.call()["exit"] == 0, "Stock worker warm-up failed.")
        baseline = generate("Baseline", resident)
        counts = cache_counts(resident)
        check(counts["entries"] == 1 and counts["extract_dirs"] == 1, f"Unexpected baseline cache: {counts}")
        repeated = generate("Unchanged", resident)
        check(cache_counts(resident) == counts, "Unchanged callee caused a second extraction.")
        initial = export("Baseline Readback", resident, baseline)
        unchanged = export("Unchanged Readback", resident, repeated)
        check(initial == dict(unchanged, wall_ms=initial["wall_ms"]) and not initial["drift"],
              "The initial and unchanged controls must match without drift.")
        before = callee.stat()
        if atomic:
            temp = root / "Replacement on Same Volume.vi"
            shutil.copyfile(donor, temp)
            os.utime(temp, ns=(before.st_atime_ns, before.st_mtime_ns))
            os.replace(temp, callee)
        else:
            shutil.copyfile(donor, callee)
            os.utime(callee, ns=(before.st_atime_ns, before.st_mtime_ns))
        after = callee.stat()
        check((after.st_size, after.st_mtime_ns) == (before.st_size, before.st_mtime_ns)
              and sha(callee) == donor_hash and donor_hash != original_hash, "Same-stat byte replacement failed.")
        records["replacement"] = {"kind": "atomic rename" if atomic else "in place",
                                  "size": after.st_size, "mtime_ns": after.st_mtime_ns,
                                  "before_sha256": original_hash, "after_sha256": donor_hash}
        if kind == "rename":
            resident_old = generate("Resident Old Contract", resident, want=0 if expected == "stock" else 2)
            if expected == "stock":
                stale = export("Resident Old Contract Readback", resident, resident_old)
                check(len(stale["drift"]) == 1 and "Output00" in stale["drift"][0], stale)
            else:
                check("has no output 'Result'" in records["Resident Old Contract"]["diagnostic"],
                      records["Resident Old Contract"])
            resident_new = generate("Resident Corrected", resident, amended, want=2 if expected == "stock" else 0)
            if expected == "stock":
                check("has no output 'Output00'" in records["Resident Corrected"]["diagnostic"],
                      records["Resident Corrected"])
            with Worker(runtime, scripts, root / "Fresh") as cold:
                generate("Fresh Old Contract", cold, want=2)
                check("has no output 'Result'" in records["Fresh Old Contract"]["diagnostic"],
                      records["Fresh Old Contract"])
                fresh_vi = generate("Fresh Corrected", cold, amended)
                fresh = export("Fresh Corrected Readback", cold, fresh_vi)
                check(not fresh["drift"], fresh)
            if expected == "patched":
                repaired = export("Resident Corrected Readback", resident, resident_new)
                check(repaired["canonical_sha256"] == fresh["canonical_sha256"], "Corrected exports diverged.")
        else:
            resident_vi = generate("Resident Reordered", resident)
            warm = export("Resident Reordered Readback", resident, resident_vi)
            with Worker(runtime, scripts, root / "Fresh") as cold:
                cold_vi = generate("Fresh Reordered", cold)
                fresh = export("Fresh Reordered Readback", cold, cold_vi)
            wanted = 2 if expected == "stock" else 0
            check(len(warm["drift"]) == wanted and not fresh["drift"], (warm, fresh))
            check(len({re.search(r'uid="([^"]+)"', line)[1] for line in warm["drift"]}) == wanted,
                  "Drift must be reported at distinct call sites.")
            check((warm["canonical_sha256"] == fresh["canonical_sha256"]) == (expected == "patched"),
                  "Unexpected parity with the cold cluster control.")
        counts_after = cache_counts(resident)
        want_entries = 1 if expected == "stock" else 2
        check(counts_after["entries"] == want_entries and counts_after["extract_dirs"] == want_entries,
              f"Unexpected caches after same-stat replacement: {counts_after}")
        records["cache"] = {"baseline": counts, "after_same_stat": counts_after}

        os.utime(callee, ns=(after.st_atime_ns, after.st_mtime_ns + 2_000_000_000))
        corrected_source = amended if kind == "rename" else caller
        timed_vi = generate("Newer Callee", resident, corrected_source)
        timed = export("Newer Callee Readback", resident, timed_vi)
        check(not timed["drift"] and timed["canonical_sha256"] == fresh["canonical_sha256"],
              "Normal changed-mtime control lost fresh behavior.")

        absent = root / "Temporarily Absent.vi"
        os.replace(callee, absent)
        missing = root / "Missing Target Caller.xml"
        # The stock resolver can search ancestor directories. Use a unique target so
        # nearby synthetic original/donor fixtures cannot satisfy the missing dependency.
        absent_name = "Unlisted Regression Callee.vi"
        missing.write_bytes(corrected_source.read_bytes().replace(
            spec["leaf"].encode("utf-8"), absent_name.encode("utf-8")))
        generate("Missing Callee", resident, missing, want=2)
        check(absent_name in records["Missing Callee"]["diagnostic"], records["Missing Callee"])
        bad = root / "Invalid Input.vi"
        bad.write_bytes(b"synthetic invalid VI for the refusal control\n")
        os.replace(bad, callee)
        generate("Malformed Callee", resident, corrected_source, want=2)
        check("cannot be read" in records["Malformed Callee"]["diagnostic"],
              records["Malformed Callee"])
        os.replace(absent, callee)
        recovered_vi = generate("Recovered", resident, corrected_source)
        recovered = export("Recovered Readback", resident, recovered_vi)
        check(not recovered["drift"] and recovered["canonical_sha256"] == fresh["canonical_sha256"],
              "Worker did not recover after callee failure.")
    write_json(base / "result.json", records)
    print(f"{kind}, {'atomic' if atomic else 'in place'}, {expected}: "
          f"{after.st_size} bytes, unchanged cache hit and fresh/error controls passed.", flush=True)
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True, help="Pinned v4.0.0 bin directory")
    parser.add_argument("--scripts", type=Path, help="Optional disposable composer directory")
    parser.add_argument("--expect", choices=("stock", "patched"), default="stock")
    parser.add_argument("--out", type=Path, required=True, help="New local work directory")
    parser.add_argument("--atomic-control", action="store_true", help="Repeat the rename case with an atomic replacement")
    args = parser.parse_args()
    runtime = args.runtime.resolve(strict=True)
    scripts = args.scripts.resolve(strict=True) if args.scripts else runtime / "scripts" / "aixml-pylabview"
    root = args.out.resolve()
    root.mkdir()
    result = {kind: scenario(runtime, scripts, root / kind, kind, args.expect)
              for kind in ("rename", "cluster")}
    if args.atomic_control:
        result["rename_atomic"] = scenario(runtime, scripts, root / "rename atomic", "rename",
                                           args.expect, atomic=True)
    write_json(root / "regression.json", result)


if __name__ == "__main__":
    main()
