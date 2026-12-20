"""Check enum typedef shapes using synthetic TypeDesc elements."""
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree as ET

backend = Path(__file__).resolve().parents[2] / "scripts" / "aixml-pylabview"
if len(sys.argv) > 1 and sys.argv[1] == "--backend":
    backend = Path(sys.argv[2]).resolve()
    del sys.argv[1:3]
sys.path.insert(0, str(backend))

from vi2aixml import _type_shape


def enum(*names):
    node = ET.Element("TypeDesc", Type="UnitUInt16")
    for name in names:
        ET.SubElement(node, "EnumLabel").text = name
    return node


class EnumShapeTests(unittest.TestCase):
    def test_same_count_reorder(self):
        self.assertNotEqual(
            _type_shape(enum("Disabled", "Record", "Replay")),
            _type_shape(enum("Disabled", "Replay", "Record")),
        )

    def test_same_count_rename(self):
        self.assertNotEqual(
            _type_shape(enum("Disabled", "Record")),
            _type_shape(enum("Disabled", "Replay")),
        )

    def test_nested_enum_reorder(self):
        def cluster_with_enum(*names):
            cluster = ET.Element("TypeDesc", Type="Cluster")
            child = enum(*names)
            child.set("Label", "Operating Mode")
            cluster.append(child)
            return cluster

        self.assertNotEqual(
            _type_shape(cluster_with_enum("Disabled", "Record", "Replay")),
            _type_shape(cluster_with_enum("Disabled", "Replay", "Record")),
        )

    def test_matching_order(self):
        self.assertEqual(
            _type_shape(enum("Disabled", "Record", "Replay")),
            _type_shape(enum("Disabled", "Record", "Replay")),
        )

    def test_changed_count(self):
        self.assertNotEqual(
            _type_shape(enum("Disabled", "Record")),
            _type_shape(enum("Disabled", "Record", "Replay")),
        )

    def test_other_child_text_is_ignored(self):
        def scalar_with_text(text):
            node = ET.Element("TypeDesc", Type="NumInt32")
            ET.SubElement(node, "DisplayHint").text = text
            return node

        self.assertEqual(
            _type_shape(scalar_with_text("donor")),
            _type_shape(scalar_with_text("copied")),
        )


if __name__ == "__main__":
    unittest.main()
