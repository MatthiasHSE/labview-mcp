#!/usr/bin/env python3
"""Exercise the wire checker with self-contained flat callers in paths with spaces."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aixml_check_wires as checker


SOURCE = r"""
<VI _name="Example.vi">
  <Control uid="1" _name="First" type="double" conIdx="0"
           ctl="C\3A\5CExample\5CReading.ctl" outputs="value:sample"/>
  <Control uid="2" _name="Second" type="double" conIdx="1" outputs="value:other"/>
  <Control uid="3" _name="error in" type="cluster{bool.status,int32.code,string.source}"
           conIdx="2" outputs="value:initial"/>
  <Call uid="4" target="Read.vi" inputs="in\3A\2Cput:sample,error in:initial"
        outputs="value:reading,alternate:alternate,error out:first"/>
  <Call uid="5" target="Adjust.vi" inputs="input:reading,offset:other,error in:first"
        outputs="result:result,error out:final,spare:unused"/>
  <Indicator uid="6" _name="Raw" type="double" conIdx="3" inputs="value:reading"/>
  <Indicator uid="7" _name="Adjusted" type="double" conIdx="4" inputs="value:result"/>
  <Indicator uid="8" _name="error out" type="cluster{bool.status,int32.code,string.source}"
             conIdx="5" inputs="value:final"/>
</VI>
"""
REPEATED = """
<VI _name="Repeat.vi">
  <Control uid="1" _name="Input" type="double" outputs="value:sample"/>
  <Call uid="2" target="Read.vi" inputs="value:sample" outputs="result:first"/>
  <Call uid="3" target="Read.vi" inputs="value:sample" outputs="result:second"/>
  <Indicator uid="4" _name="First" type="double" inputs="value:first"/>
  <Indicator uid="5" _name="Second" type="double" inputs="value:second"/>
</VI>
"""


def reorder_and_renumber(xml: str) -> str:
    root = ET.fromstring(xml)
    root[:] = reversed(list(root))
    for element in root:
        element.set("uid", f"new-{element.get('uid')}")
        element.set("uid_parent", "root")
        for attribute in ("inputs", "outputs"):
            if attribute in element.attrib:
                entries = []
                for entry in element.get(attribute).split(","):
                    terminal, net = entry.split(":")
                    entries.append(f"{terminal}:{'net-' + net if net else ''}")
                element.set(attribute, ",".join(reversed(entries)))
    return '<?lvmcp pane="4834"?>\n' + ET.tostring(root, encoding="unicode")


class CheckerTests(unittest.TestCase):
    def run_checker(self, source: str, actual: str | None) -> tuple[int, str]:
        with tempfile.TemporaryDirectory(prefix="wire checks ") as directory:
            expected_path = Path(directory) / "expected caller.xml"
            actual_path = Path(directory) / "saved caller.xml"
            expected_path.write_text(source, encoding="utf-8")
            if actual is not None:
                actual_path.write_text(actual, encoding="utf-8")
            argv = [str(expected_path), str(actual_path)]
            with redirect_stdout(io.StringIO()), \
                    redirect_stderr(io.StringIO()) as stderr:
                status = checker.main(argv)
                return status, stderr.getvalue()

    def test_uid_net_order_and_typedef_escape_changes(self) -> None:
        actual = reorder_and_renumber(SOURCE).replace(r"C\3A", "C:")
        actual = actual.replace(r"in\3A\2Cput", r"in\3a\2cput")
        self.assertEqual(self.run_checker(SOURCE, actual), (0, ""))

    def test_changed_or_extra_wires_and_node_identities(self) -> None:
        changes = [
            ("input:reading,offset:other", "input:other,offset:reading", "expected driver"),
            ('inputs="value:reading"', 'inputs="value:result"', "expected driver"),
            ('inputs="value:reading"', 'inputs="value:"', "found unwired"),
            ("error in:first", "error in:initial", "expected driver"),
            ("input:reading", "input:alternate", "found Call 'Read.vi' terminal 'alternate'"),
            ("error in:first", "error in:first,extra:other", "expected driver unwired"),
            (",spare:unused", "", "missing output net"),
            (",spare:unused", ",spare:unused,extra:additional", "unexpected output net"),
            ('target="Read.vi"', 'target="Wrong.vi"', "unexpected 1 x Call"),
            ('_name="Raw"', '_name="Wrong"', "unexpected 1 x Indicator"),
            ('conIdx="3"', 'conIdx="6"', "connector 6"),
            ('_name="Raw" type="double"', '_name="Raw" type="single"', "single"),
            (r"Reading.ctl", r"Other.ctl", "Other.ctl"),
            ('<VI _name="Example.vi">', '<VI _name="Different.vi">', "expected VI"),
            ("</VI>", '<Call uid="9" target="Extra.vi"/></VI>', "unexpected 1 x Call"),
        ]
        for old, new, diagnostic in changes:
            with self.subTest(old=old, new=new):
                status, stderr = self.run_checker(SOURCE, SOURCE.replace(old, new))
                self.assertEqual(status, 1)
                self.assertIn(diagnostic, stderr)

    def test_distinct_repeated_calls_match_and_rewire_fails(self) -> None:
        self.assertEqual(self.run_checker(REPEATED, reorder_and_renumber(REPEATED)), (0, ""))
        status, stderr = self.run_checker(
            REPEATED, REPEATED.replace('inputs="value:second"', 'inputs="value:first"'))
        self.assertEqual(status, 1)
        self.assertIn("repeated calls", stderr)

    def test_indistinguishable_repeated_calls_are_rejected(self) -> None:
        ambiguous = REPEATED.replace(' inputs="value:first"', '').replace(
            ' inputs="value:second"', '')
        status, stderr = self.run_checker(ambiguous, reorder_and_renumber(ambiguous))
        self.assertEqual(status, 1)
        self.assertIn("repeated calls", stderr)

    def test_invalid_or_unsupported_evidence_is_rejected(self) -> None:
        changes = [
            ("<VI", "<!DOCTYPE VI><VI", "DOCTYPE"),
            ("</VI>", "", "line"),
            ('uid="2"', 'uid="1"', "duplicate UID"),
            ('conIdx="3"', 'conIdx="4"', "duplicate connector"),
            ('uid="2"', 'uid="2" uid_parent="not-root"', "nesting"),
            ('uid="2"', 'uid="2" inputs="value:other"', "panel wire terminals"),
            ("value:sample", "value:other", "multiple producers"),
            ("input:reading", "input:unknown", "no producer"),
            ("input:reading", "input:result", "cycle"),
            ("input:reading", "input:reading,input:other", "duplicate terminal"),
            ("input:reading", "input:reading:other", "malformed terminal mapping"),
            ("input:reading", r"input:read\ZZing", "malformed terminal mapping"),
            ('target="Adjust.vi"', 'target="Adjust.vi" instance="Selected.vi"', "unsupported"),
            ('<Call uid="5"', '<Node uid="5"', "unsupported element"),
        ]
        for old, new, diagnostic in changes:
            with self.subTest(old=old, new=new):
                status, stderr = self.run_checker(SOURCE, SOURCE.replace(old, new))
                self.assertEqual(status, 1)
                self.assertIn(diagnostic, stderr)
        self.assertEqual(self.run_checker(SOURCE, None)[0], 1)


if __name__ == "__main__":
    unittest.main()
