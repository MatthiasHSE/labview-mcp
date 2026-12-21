#!/usr/bin/env python3
"""Run the standalone Call input repair tests using Python 3.9+."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from aixml_repair_call_inputs import repair


TRUSTED = br"""<VI _name="Example.vi" description="Caf&#233;">
  <Control uid="4200" type="double" value="0" outputs="value:left" />
  <Control uid="4201" type="double" value="0" outputs="value:right" />
  <Call uid="4202" target="Difference.vi" inputs='X\3A value:left,Y:right' outputs="Result:gap" />
  <Call uid="4203" target="Square.vi" inputs="X:gap" outputs="Result:square" />
  <Indicator uid="4204" type="double" value="0" inputs="value:square" />
</VI>
<?lvmcp pane="4834"?>
"""
SWAPPED = TRUSTED.replace(br"X\3A value:left,Y:right", br"X\3A value:right,Y:left")


class RepairTest(unittest.TestCase):
    def test_restore_swapped_and_missing_wires(self):
        for candidate in (
            SWAPPED,
            TRUSTED.replace(b',Y:right', b''),
            TRUSTED.replace(b'Y:right', b'Y:'),
        ):
            with self.subTest(candidate=candidate):
                self.assertEqual(repair(TRUSTED, candidate), TRUSTED)

        missing = TRUSTED.replace(br" inputs='X\3A value:left,Y:right'", b'')
        expected = missing.replace(b'<Call uid="4202"', br'<Call inputs="X\3A value:left,Y:right" uid="4202"')
        self.assertEqual(repair(TRUSTED, missing), expected)
        self.assertEqual(repair(TRUSTED, expected), expected)

    def test_keep_descriptions_and_xml_formatting(self):
        candidate = (
            SWAPPED.replace(b'description="Caf&#233;"', b'description="Reviewed"')
            .replace(b'  <Control uid="4200" type="double"', b'\t<Control type="double" uid="4200"')
            .replace(b"' outputs=\"Result:gap\"", b"'\toutputs=\"Result:gap\"")
            .replace(b'inputs="X:gap"', b'inputs = "X:gap"')
        )
        expected = candidate.replace(br"X\3A value:right,Y:left", br"X\3A value:left,Y:right")
        self.assertEqual(repair(TRUSTED, candidate), expected)
        self.assertEqual(repair(TRUSTED, expected), expected)

    def test_leave_equivalent_input_lists_untouched(self):
        candidate = TRUSTED.replace(br"X\3A value:left,Y:right", br"Y:right,X\3a value:left")
        self.assertEqual(repair(TRUSTED, candidate), candidate)

    def test_preserve_encoding_and_panel_bytes(self):
        trusted = TRUSTED.replace(b"Caf&#233;", "Café".encode()).replace(b"\n", b"\r\n")
        candidate = trusted.replace(b"X:gap", b"X:left")
        self.assertEqual(repair(trusted, candidate), trusted)

    def test_reject_other_changes(self):
        for before, after in (
            (b'pane="4834"', b'pane="4833"'),
            (b'target="Square.vi"', b'target="Cube.vi"'),
            (b'outputs="Result:gap"', b'outputs="Result:other"'),
            (b'outputs="Result:gap"', b'outputs="Different:gap"'),
            (b'inputs="value:square"', b'inputs="value:gap"'),
            (b'type="double"', b'type="int32"'),
        ):
            with self.subTest(before=before):
                candidate = TRUSTED.replace(before, after)
                self.assertNotEqual(candidate, TRUSTED)
                with self.assertRaises(ValueError):
                    repair(TRUSTED, candidate)

    def test_reject_ambiguous_evidence(self):
        for before, after, reason in (
            (b'Y:right', b'Unknown:right', 'unknown candidate input'),
            (b'Y:right', b'Y:unknown', 'unknown source'),
            (b'Y:right', b'Y:right,Y:left', 'duplicate pin'),
            (br'Y:right', br'X\3a value:right', 'duplicate pin'),
            (b'Y:right', b'Y:right:extra', 'malformed'),
            (b'Y:right', br'Y:\broken', 'malformed'),
            (b'value:right', b'value:left', 'duplicate producer'),
            (b'uid="4203"', b'uid="4202"', 'duplicate uid'),
            (b'X:gap', b'X:square', 'cycle'),
            (b'Y:right', b'Y:square', 'cycle'),
            (b'uid="4203"', b'uid="4203" uid_parent="4201"', 'root diagram'),
            (b'outputs="Result:square"', b'', 'explicit outputs'),
            (b'"4834"?>', b'"4834" ?', 'unclosed token'),
            (b'<VI ', b'<!DOCTYPE VI><VI ', 'DOCTYPE'),
            (b'<Indicator ', b'<Structure><Indicator ', 'unsupported element'),
            (b'<VI ', b'<VI xmlns="urn:demo" ', 'namespaced'),
            (b' inputs="X:gap"', b' Inputs="X:gap"', 'unsupported attribute'),
        ):
            with self.subTest(after=after):
                with self.assertRaisesRegex(ValueError, reason):
                    repair(TRUSTED, TRUSTED.replace(before, after))

    def test_reject_bad_trusted_plan(self):
        with self.assertRaisesRegex(ValueError, "trusted plan.*unknown source"):
            repair(TRUSTED.replace(b"Y:right", b"Y:unknown"), SWAPPED)

    def test_cli_with_paths_containing_spaces(self):
        script = Path(__file__).resolve().with_name("aixml_repair_call_inputs.py")
        with tempfile.TemporaryDirectory(prefix="call repair ") as folder:
            trusted = Path(folder) / "trusted plan.xml"
            candidate = Path(folder) / "candidate plan.xml"
            repaired = Path(folder) / "repaired plan.xml"
            trusted.write_bytes(TRUSTED)
            candidate.write_bytes(SWAPPED)
            args = [sys.executable, str(script), str(trusted), str(candidate)]

            def run(*extra):
                return subprocess.run(
                    [*args, *map(str, extra)], cwd=folder, capture_output=True,
                    env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                )

            preview = run()
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertIn(b"--- candidate.xml", preview.stdout)
            self.assertIn(b"+++ repaired.xml", preview.stdout)
            self.assertEqual(candidate.read_bytes(), SWAPPED)
            self.assertFalse(repaired.exists())

            written = run("--out", repaired)
            self.assertEqual(written.returncode, 0, written.stderr)
            self.assertEqual(repaired.read_bytes(), TRUSTED)
            for path in (trusted, candidate, repaired):
                self.assertEqual(run("--out", path).returncode, 1)
            self.assertEqual(candidate.read_bytes(), SWAPPED)
            self.assertEqual(trusted.read_bytes(), TRUSTED)
            self.assertEqual(repaired.read_bytes(), TRUSTED)

            args[-1] = str(repaired)
            self.assertIn(b"No Call input repairs needed.", run().stdout)
            args[-1] = str(candidate)
            candidate.write_bytes(SWAPPED.replace(b'pane="4834"', b'pane="4833"'))
            rejected = run("--out", Path(folder) / "rejected.xml")
            self.assertEqual(rejected.returncode, 1)
            self.assertFalse((Path(folder) / "rejected.xml").exists())


if __name__ == "__main__":
    unittest.main()
