"""Run the required-pin fixture through real stock public tools and raw composer modes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import time
import xml.etree.ElementTree as ET


HERE = Path(__file__).resolve().parent
FIXTURES = runpy.run_path(str(HERE / "fixtures.py"))
LEAF, CALLER, CASES = (FIXTURES[key] for key in ("LEAF", "CALLER", "CASES"))
MODES = ("raw", "raw strict", "public validate")


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def json_result(output):
    try:
        return json.loads(output)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Expected a JSON tool response: {output[:300]}") from exc


class Replay:
    def __init__(self, runtime, exe, composer, work):
        self.python = runtime / "pylabview/python.exe"
        self.exe = exe
        self.composer = composer
        self.work = work
        self.work.mkdir()
        private = self.work / "private"
        private.mkdir()
        self.env = dict(os.environ, TEMP=str(private), TMP=str(private), TMPDIR=str(private),
                        LABVIEWMCP_PYLABVIEW=str(runtime / "pylabview"),
                        LABVIEWMCP_AIXML_COMPOSER=str(composer),
                        LABVIEWMCP_HIDE_LABVIEW="1", LABVIEWMCP_READER_PREWARM="0",
                        LABVIEWMCP_CACHE_DIR=str(private / "cache"),
                        LABVIEWMCP_SETTINGS=str(private / "settings.json"),
                        PYTHONDONTWRITEBYTECODE="1")
        self.raw = [self.python, "-B", composer / "aixml2vi.py", "--parts", composer / "parts"]
        self.read = [self.python, "-B", composer / "vi2aixml.py", "--full-link-check"]

    def invoke(self, argv, path, title):
        start = time.perf_counter()
        run = subprocess.run(argv, cwd=path, env=self.env, capture_output=True, timeout=40)
        duration = round((time.perf_counter() - start) * 1000, 1)
        (path / f"{title}.stdout").write_bytes(run.stdout)
        (path / f"{title}.stderr").write_bytes(run.stderr)
        return run.returncode, run.stdout.decode("utf-8", "replace"), run.stderr.decode("utf-8", "replace"), duration

    def run(self, case, mode, fixture):
        path = self.work / case / mode
        path.mkdir(parents=True)
        for name in (LEAF, CALLER):
            source_tree = FIXTURES["leaf"]() if name == LEAF else FIXTURES["caller"](case)
            ET.indent(source_tree, space="  ")
            (path / Path(name).with_suffix(".xml")).write_text(
                ET.tostring(source_tree, encoding="unicode") + "\n", encoding="utf-8")
        leaf_source = path / Path(LEAF).with_suffix(".xml")
        leaf = path / LEAF
        code, _, _, _ = self.invoke(
            [*self.raw, "--default-pane", "4815", leaf_source, leaf], path, "callee")
        if code or not leaf.exists():
            raise RuntimeError(f"Callee not written in {path}")
        target = path / CALLER
        source = target.with_suffix(".xml")
        response = {}
        if mode.startswith("raw"):
            flags = ["--validate"] if mode == "raw strict" else []
            code, out, err, duration = self.invoke(
                [*self.raw, "--default-pane", "4815", *flags, source, target], path, "answer")
        else:
            params = dict(aiXmlFilePath=str(source), backend="pylabview", timeoutSeconds=12)
            argfile = path / "args.json"
            argfile.write_text(json.dumps(params, indent=2) + "\n", encoding="utf-8")
            code, out, err, duration = self.invoke([self.exe, "--call", "lvai_validate_aixml", "--args", argfile], path, "answer")
            response = json_result(out)

        compact = response
        needles = ("required input 'Left Operand' is not wired",)
        diagnostics = [needle for needle in needles if needle in out or needle in err]
        record = {"case": case, "mode": mode, "logical_expected": fixture,
                  "process_exit": code, "caller_written": target.is_file(), "wall_ms": duration,
                  "diagnostics": diagnostics, "present_machine_fields": {}}
        machine_keys = ("ok", "errorCode", "errorKind", "failedAtStep", "validatedBy", "refused",
                        "executable", "execState", "execStateMeasured", "viExistsNow", "nothingWritten")
        for name in machine_keys:
            if name in compact:
                record["present_machine_fields"][name] = compact[name]
        if target.is_file():
            readback = target.with_suffix(".readback.xml")
            code, _, _, _ = self.invoke([*self.read, target, readback], path, "readback")
            if code:
                raise RuntimeError(f"Could not read emitted caller {target}")
            xml = ET.parse(readback).getroot()
            call = xml.find("./Call")
            if call is None or call.get("target") != LEAF:
                raise RuntimeError(f"Saved caller target differs in {target}")
            inputs = dict(p.split(":", 1) for p in call.get("inputs").split(","))
            record["saved_call_inputs"] = inputs
            record["sha256"] = checksum(target)
        return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--exe", type=Path, help="Override with the built pinned main CLI")
    parser.add_argument("--composer", type=Path, help="Override with pinned main's scripts/aixml-pylabview")
    parser.add_argument("--case", action="append", choices=CASES)
    parser.add_argument("--mode", action="append", choices=MODES)
    args = parser.parse_args()
    runtime = args.runtime.resolve()
    exe = (args.exe or runtime / "LabVIEWMCP.exe").resolve()
    composer = (args.composer or runtime / "scripts/aixml-pylabview").resolve()
    run = Replay(runtime, exe, composer, args.work.resolve())

    rows = []
    summary = run.work / "matrix.json"
    try:
        for case in args.case or CASES:
            for mode in args.mode or MODES:
                row = run.run(case, mode, CASES[case])
                rows.append(row)
                print(f"{case} / {mode}: exit {row['process_exit']}, file {row['caller_written']}", flush=True)
    finally:
        provenance = {"exe_sha256": checksum(exe), "composer_sha256": checksum(composer / "aixml2vi.py")}
        summary.write_text(json.dumps({"implementation": provenance, "rows": rows}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
