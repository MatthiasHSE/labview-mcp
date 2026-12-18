import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from build_library_native_helper import emit
from build_library_runner import build
from typed_codegen_delivery import PROFILE, vectors


class NativeWiringSourceTests(unittest.TestCase):
    def assert_case_tunnels(self, root):
        cases = root.findall(".//Structure[@_name='Case Structure']")
        self.assertTrue(cases)
        for case in cases:
            ids = [tunnel.attrib["_id"] for tunnel in case.findall("Tunnel")]
            self.assertEqual(len(ids), len(set(ids)))
            for prefix in ("In", "Out"):
                numbers = sorted(int(name[len(prefix):]) for name in ids if name.startswith(prefix))
                self.assertEqual(numbers, list(range(1, len(numbers) + 1)))
            for frame in case.findall("CaseFrame"):
                self.assertTrue(all(tunnel.attrib["_id"] in ids for tunnel in frame.findall("Tunnel")))

    def test_worker_emits_one_based_case_tunnels(self):
        ports = tuple((name, direction == "inputs") for name, (direction, _, _) in PROFILE.items())
        with tempfile.TemporaryDirectory() as directory:
            helper = Path(directory) / "native-wire.xml"
            emit(helper, qualified_callee="Sample Ordering.lvlib:Order Samples.vi",
                 ports=ports, typedef_label="settings", typedef_kind=1)
            self.assert_case_tunnels(ET.parse(helper).getroot())

    def test_typed_runner_emits_one_based_case_tunnels(self):
        self.assert_case_tunnels(ET.fromstring(build()))

    def test_example_accepts_distinct_vectors_and_rejects_duplicate_values(self):
        cases = json.loads((Path(__file__).parent / "example/cases.json").read_text(encoding="utf-8"))
        self.assertEqual(vectors(cases), cases)
        first = cases[0]
        duplicate = json.loads(json.dumps(first))
        duplicate["name"] = "same native values"
        duplicate["inputs"]["samples[-]"] = [float(value) for value in first["inputs"]["samples[-]"]]
        with self.assertRaisesRegex(ValueError, "distinct typed inputs"):
            vectors([first, duplicate])


if __name__ == "__main__":
    unittest.main()
