#!/usr/bin/env python3
"""Exercise the offline batch checker CLI with synthetic saved replies."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("check_run_batch.py").resolve()
VI_PATH = "Example project/Example.vi"


class BatchCheckTest(unittest.TestCase):
    def setUp(self):
        self.expected = [
            {"inputs": {"x": ["1", "2"]}, "expected": {
                "values": [1, False, {"size": 2}],
                "error out": {"status": False, "code": 0, "source": ""},
            }},
            {"inputs": {"x": []}, "expected": {
                "values": [],
                "error out": {"status": True, "code": 42, "source": "Input out of range"},
            }},
        ]
        self.reply = {
            "ok": True, "viPath": VI_PATH, "sets": 2, "runsDone": 2, "runsFailed": 0,
            "runs": [
                {"ok": True, "set": index, "inputs": copy.deepcopy(row["inputs"]),
                 "values": copy.deepcopy(row["expected"]), "runMs": 1}
                for index, row in enumerate(self.expected)
            ],
            "note": "The VI's own error is under values.",
        }
        directory = tempfile.TemporaryDirectory(prefix="saved batch with spaces ")
        self.addCleanup(directory.cleanup)
        self.expected_path = Path(directory.name) / "expected rows.json"
        self.reply_path = Path(directory.name) / "saved reply.json"

    def run_checker(self, expected, reply):
        self.expected_path.write_text(expected, encoding="utf-8")
        self.reply_path.write_text(reply, encoding="utf-8")
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), str(self.expected_path),
             str(self.reply_path), "--vi-path", VI_PATH],
            capture_output=True, text=True, check=False,
        )

    def assert_rejected(self, reply, diagnostic, expected=None):
        expected = json.dumps(self.expected) if expected is None else expected
        result = self.run_checker(expected, reply)
        self.assertEqual(result.returncode, 1, result)
        self.assertIn(diagnostic, result.stderr)

    def test_exact_outputs_and_expected_active_error(self):
        self.reply["runs"][0]["values"]["values"][0] = 1.0
        result = self.run_checker(json.dumps(self.expected), json.dumps(self.reply))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("2 runs", result.stdout)

    def test_batch_identity_and_completion(self):
        for changes, diagnostic in (
            ({"viPath": "A different VI.vi"}, "reply.viPath"),
            ({"ok": 1}, "did not report ok=true"),
            ({"sets": True}, "reply.sets"),
            ({"runsDone": 1}, "reply.runsDone"),
            ({"runsFailed": 1}, "reply.runsFailed"),
            ({"nextSet": 1}, "nextSet"),
            ({"typedefDrift": []}, "typedefDrift"),
            ({"runs": [self.reply["runs"][0]]}, "reply.runs"),
            ({"runs": list(reversed(self.reply["runs"]))}, "runs[0].set"),
        ):
            with self.subTest(changes=changes):
                self.assert_rejected(json.dumps(dict(self.reply, **changes)), diagnostic)

    def test_row_identity_and_status(self):
        for changes, diagnostic in (
            ({"set": False}, "runs[0].set"),
            ({"ok": False}, "runs[0]: run did not report ok=true"),
            ({"inputs": {"x": ["2", "1"]}}, "runs[0].inputs"),
            ({"answer": {}}, "answer"),
            ({"skipped": True}, "skipped"),
            ({"valueDetails": {"values": {"problem": "No native value"}}}, "valueDetails"),
            ({"targetEndedBeforeAbort": False}, "targetEndedBeforeAbort"),
        ):
            with self.subTest(changes=changes):
                reply = copy.deepcopy(self.reply)
                reply["runs"][0].update(changes)
                self.assert_rejected(json.dumps(reply), diagnostic)

    def test_wrong_nested_values_or_incomplete_outputs(self):
        for index, changes, diagnostic in (
            (0, {"values": [True, False, {"size": 2}]}, "JSON types differ"),
            (0, {"values": [1, False]}, "array lengths differ"),
            (0, {"values": [1, False, {"size": 3}]}, "expected 2, got 3"),
            (0, {"unapproved": 1}, "extra keys"),
            (1, {"error out": {"status": True, "code": 41, "source": "Input out of range"}},
             "expected 42, got 41"),
        ):
            with self.subTest(index=index, changes=changes):
                reply = copy.deepcopy(self.reply)
                reply["runs"][index]["values"].update(changes)
                self.assert_rejected(json.dumps(reply), diagnostic)
        del self.reply["runs"][0]["values"]["error out"]
        self.assert_rejected(json.dumps(self.reply), "missing keys")

    def test_numbers_keep_input_spelling_and_output_precision(self):
        self.expected[0]["inputs"]["x"] = 1
        self.reply["runs"][0]["inputs"]["x"] = 1.0
        self.assert_rejected(json.dumps(self.reply), "runs[0].inputs")
        self.reply["runs"][0]["inputs"]["x"] = 1
        self.expected[0]["expected"]["values"][0] = 9007199254740993
        self.reply["runs"][0]["values"]["values"][0] = 9007199254740992.0
        self.assert_rejected(json.dumps(self.reply), "expected 9007199254740993")

    def test_ambiguous_malformed_or_nonfinite_json(self):
        reply = json.dumps(self.reply)
        self.assert_rejected(reply, "nonempty array", expected="[]")
        self.assert_rejected(reply, "duplicate object key", expected='[{"inputs":{}, "inputs":{}}]')
        self.assert_rejected(reply.replace('"sets": 2', '"sets": 1, "sets": 2'), "duplicate object key")
        self.assert_rejected(reply + "\n{}", "Extra data")
        for token in ("NaN", "Infinity", "-Infinity", "1e999"):
            with self.subTest(token=token):
                self.assert_rejected(reply.replace('"runMs": 1', '"runMs": ' + token), "nonfinite")


if __name__ == "__main__":
    unittest.main()
