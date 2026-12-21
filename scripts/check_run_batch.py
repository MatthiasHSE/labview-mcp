#!/usr/bin/env python3
"""Check an lvai_run_vi_and_read_values inputSetsJson reply offline.

    python scripts/check_run_batch.py expected.json reply.json --vi-path "C:/VIs/Example.vi"
    python scripts/check_run_batch_test.py

Save the tool's JSON payload as reply.json. Use an independently approved,
nonempty array of rows in expected.json, each containing the submitted
"inputs" object and the complete "expected" output map. For example:

    [{"inputs":{"x":"2"},"expected":{"doubled":4}}]

Supply the exact viPath used in the request. The checker requires every run to
complete in order, compares echoed input objects (including numeric spellings),
and compares all output labels and nested values. Output numbers compare
exactly by value, so 4 and 4.0 agree and true is distinct from 1. An expected
active LabVIEW error cluster is an output value. Use ordinary runs with native
values (the default includeXml=false) and no snapshots or value details.

Exit 0 for a matching batch, 1 for invalid evidence or a mismatch, and 2 for
command-line usage errors. Requires only the Python 3 standard library.
"""
import argparse
from decimal import Decimal, DecimalException
import json
import math
from pathlib import Path
import sys
from typing import Any, List, Optional, Tuple


class JsonNumber(str):
    """Keep the original numeric token for input identity checks."""


def parse_number(token: str) -> JsonNumber:
    if not math.isfinite(float(token)):
        raise ValueError(f"nonfinite number {token!r}")
    return JsonNumber(token)


def unique_object(pairs: List[Tuple[str, Any]]) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate object key {key!r}")
        obj[key] = value
    return obj


def read_json(path: Path) -> Any:
    try:
        return json.loads(
            path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_object,
            parse_int=parse_number, parse_float=parse_number, parse_constant=parse_number,
        )
    except (OSError, ValueError, RecursionError) as error:
        raise ValueError(f"{path}: {error}") from error


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def compare(expected: Any, actual: Any, where: str, *, input_value: bool = False) -> None:
    require(type(expected) is type(actual), f"{where}: JSON types differ")
    if isinstance(expected, dict):
        missing = sorted(expected.keys() - actual.keys())
        extra = sorted(actual.keys() - expected.keys())
        require(not missing and not extra, f"{where}: missing keys {missing}, extra keys {extra}")
        for key in expected:
            compare(expected[key], actual[key], f"{where}[{key!r}]", input_value=input_value)
    elif isinstance(expected, list):
        require(len(expected) == len(actual), f"{where}: array lengths differ")
        for index, (expected_item, actual_item) in enumerate(zip(expected, actual)):
            compare(expected_item, actual_item, f"{where}[{index}]", input_value=input_value)
    elif isinstance(expected, JsonNumber) and not input_value:
        require(Decimal(expected) == Decimal(actual), f"{where}: expected {expected}, got {actual}")
    else:
        require(expected == actual, f"{where}: expected {expected!r}, got {actual!r}")


def check_batch(expected: Any, reply: Any, vi_path: str) -> int:
    require(isinstance(expected, list) and bool(expected), "expected a nonempty array of rows")
    require(isinstance(reply, dict), "reply: expected a batch object")
    require(reply.get("ok") is True, "reply: batch did not report ok=true")
    require(type(reply.get("viPath")) is str and reply["viPath"] == vi_path,
            "reply.viPath: does not match --vi-path")
    for field, value in (("sets", len(expected)), ("runsDone", len(expected)), ("runsFailed", 0)):
        count = reply.get(field)
        require(isinstance(count, JsonNumber) and count == str(value),
                f"reply.{field}: expected integer {value}")
    unexpected = sorted(set(reply) - {"ok", "viPath", "sets", "runsDone", "runsFailed", "runs", "elapsedMs", "note"})
    require(not unexpected, f"reply: unsupported batch fields {unexpected}")
    runs = reply.get("runs")
    require(isinstance(runs, list) and len(runs) == len(expected),
            "reply.runs: expected one run per approved row")

    for index, (row, run) in enumerate(zip(expected, runs)):
        where = f"runs[{index}]"
        require(isinstance(row, dict) and set(row) == {"inputs", "expected"}
                and isinstance(row["inputs"], dict)
                and isinstance(row["expected"], dict) and bool(row["expected"]),
                f"expected[{index}]: require an inputs object and a nonempty expected output map")
        require(isinstance(run, dict), f"{where}: expected an object")
        set_index = run.get("set")
        require(isinstance(set_index, JsonNumber) and set_index == str(index),
                f"{where}.set: expected integer {index}")
        require(run.get("ok") is True, f"{where}: run did not report ok=true")
        unexpected = sorted(set(run) - {"set", "inputs", "ok", "values", "elapsedMs", "runMs"})
        require(not unexpected, f"{where}: unsupported run fields {unexpected}")
        compare(row["inputs"], run.get("inputs"), f"{where}.inputs", input_value=True)
        compare(row["expected"], run.get("values"), f"{where}.values")
    return len(runs)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("expected", type=Path, help="approved JSON input and output rows")
    parser.add_argument("reply", type=Path, help="captured JSON batch payload")
    parser.add_argument("--vi-path", required=True, help="exact VI path supplied to the tool")
    args = parser.parse_args(argv)
    if not args.vi_path.strip():
        parser.error("--vi-path must be nonempty")
    try:
        count = check_batch(read_json(args.expected), read_json(args.reply), args.vi_path)
    except (ValueError, DecimalException, RecursionError) as error:
        print(f"Batch check failed: {error}", file=sys.stderr)
        return 1
    print(f"Batch check passed ({count} runs).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
