#!/usr/bin/env python3
"""Compare the wire topology of an intended flat caller and its saved AIXML export.

    python scripts/aixml_check_wires.py expected.xml actual.xml
    python -B scripts/aixml_check_wires_test.py

Requires Python 3.9 or later and uses only the standard library.
Use the authored caller as expected and a full export of the saved VI as actual.
Both files must contain a named VI with flat Control, Indicator and ordinary
static Call elements and explicit output nets. This checks the driver and its
terminal for every wired consumer terminal, including fanout and error wiring.
It also checks the panel terminal identities, named output terminals and Call
target strings. UIDs, net names and XML order can differ between files. Repeated
calls must be uniquely distinguishable by their labeled connections.

This is an offline comparison of XML evidence. It does not check resolved file
paths, connector pane patterns, values, compilation or execution. Exporter
processing instructions and layout metadata do not participate. Structures,
primitive nodes, polymorphic calls and implicit output nets are unsupported.

Exit 0 for a match, 1 for differences or invalid evidence, 2 for usage errors.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET


Endpoint = tuple[str, str]  # Element UID, terminal name.
Identity = tuple[str, ...]
ESCAPE = re.compile(r"\\([0-9a-fA-F]{2})")


class EvidenceError(ValueError):
    """The input cannot establish an unambiguous flat wire graph."""


class FlatXML(ET.TreeBuilder):
    def doctype(self, name: str, public_id: str | None, system_id: str | None) -> None:
        raise EvidenceError("a DOCTYPE is unsupported")


@dataclass
class Diagram:
    name: str
    nodes: dict[str, Identity]
    outputs: set[Endpoint]
    drivers: dict[Endpoint, Endpoint]


def unescape(value: str) -> str:
    return ESCAPE.sub(lambda match: chr(int(match[1], 16)), value)


def terminal_nets(value: str, context: str) -> dict[str, str]:
    pairs = {}
    if not value:
        return pairs
    # Delimiters inside names are encoded as \XX and decoded after splitting.
    for entry in value.split(","):
        pieces = entry.split(":")
        if len(pieces) != 2 or "\\" in ESCAPE.sub("", entry):
            raise EvidenceError(f"{context}: malformed terminal mapping {entry!r}")
        terminal, net = map(unescape, pieces)
        if not terminal.strip() or terminal in pairs or (net and not net.strip()):
            raise EvidenceError(f"{context}: empty or duplicate terminal mapping {entry!r}")
        pairs[terminal] = net
    return pairs


def required(element: ET.Element, attribute: str, context: str) -> str:
    value = element.get(attribute, "")
    if not value.strip():
        raise EvidenceError(f"{context}: missing {attribute}")
    return value


def read_diagram(path: Path) -> Diagram:
    root = ET.parse(path, parser=ET.XMLParser(target=FlatXML())).getroot()
    if root.tag != "VI" or (root.text or "").strip():
        raise EvidenceError("expected a flat VI root")
    diagram = Diagram(required(root, "_name", "VI"), {}, set(), {})
    panel_identities = set()
    pane_positions = set()
    producers: dict[str, Endpoint] = {}
    consumers: dict[Endpoint, str] = {}

    for element in root:
        kind = element.tag
        if (kind not in {"Control", "Indicator", "Call"} or len(element)
                or (element.text or "").strip() or (element.tail or "").strip()
                or element.get("uid_parent", "root") != "root"):
            raise EvidenceError(f"unsupported element or nesting at {kind!r}")
        uid = required(element, "uid", kind)
        context = f"{kind} uid {uid!r}"
        if uid == "root" or uid in diagram.nodes:
            raise EvidenceError(f"{context}: reserved or duplicate UID")
        if kind == "Call":
            if "instance" in element.attrib or "adapt" in element.attrib:
                raise EvidenceError(f"{context}: polymorphic or adapting Call is unsupported")
            identity = (kind, required(element, "target", context))
        else:
            name = required(element, "_name", context)
            data_type = required(element, "type", context)
            index = element.get("conIdx", "")
            connection = element.get("connection", "required" if index else "")
            if "conIdx" in element.attrib:
                if not re.fullmatch(r"[0-9]+", index):
                    raise EvidenceError(f"{context}: invalid connector position {index!r}")
                index = index.lstrip("0") or "0"
                if index in pane_positions:
                    raise EvidenceError(f"{context}: duplicate connector position {index}")
                pane_positions.add(index)
            if connection not in {"", "required", "recommended", "optional"}:
                raise EvidenceError(f"{context}: unsupported connection rule {connection!r}")
            panel_key = (kind, name, index)
            if panel_key in panel_identities:
                raise EvidenceError(f"{context}: duplicate panel terminal {name!r}")
            panel_identities.add(panel_key)
            identity = (*panel_key, data_type, connection, unescape(element.get("ctl", "")))
        diagram.nodes[uid] = identity

        inputs = terminal_nets(element.get("inputs", ""), f"{context} inputs")
        outputs = terminal_nets(element.get("outputs", ""), f"{context} outputs")
        if ((kind == "Control" and (inputs or set(outputs) - {"value"}))
                or (kind == "Indicator" and (outputs or set(inputs) - {"value"}))):
            raise EvidenceError(f"{context}: unsupported panel wire terminals")

        for terminal, net in outputs.items():
            if net:
                if net in producers:
                    raise EvidenceError(f"{context}: multiple producers for net {net!r}")
                producers[net] = (uid, terminal)
                diagram.outputs.add((uid, terminal))
        for terminal, net in inputs.items():
            if net:
                consumers[uid, terminal] = net

    order = TopologicalSorter()
    for sink, net in consumers.items():
        if net not in producers:
            raise EvidenceError(f"uid {sink[0]!r} input {sink[1]!r}: no producer for net {net!r}")
        driver = producers[net]
        diagram.drivers[sink] = driver
        order.add(sink[0], driver[0])
    try:
        tuple(order.static_order())
    except CycleError as error:
        raise EvidenceError("cycle in flat wire graph") from error
    if not consumers or not any(identity[0] == "Call" for identity in diagram.nodes.values()):
        raise EvidenceError("expected at least one Call and a wire")
    return diagram


def describe(identity: Identity) -> str:
    kind, name, *panel = identity
    if not panel:
        return f"{kind} {name!r}"
    index, data_type, connection, typedef = panel
    details = [data_type]
    if index:
        details.append(f"connector {index}, {connection}")
    if typedef:
        details.append(f"typedef {typedef!r}")
    return f"{kind} {name!r} ({', '.join(details)})"


def match_nodes(expected: Diagram, actual: Diagram) -> dict[str, str]:
    """Pair repeated calls only when their terminal-labeled neighborhoods identify them."""
    identities: dict[Identity, int] = {}
    colors = {}
    neighbors = defaultdict(list)
    for side, diagram in enumerate((expected, actual)):
        for uid, identity in diagram.nodes.items():
            colors[side, uid] = identities.setdefault(identity, len(identities))
        for (sink, input_pin), (driver, output_pin) in diagram.drivers.items():
            neighbors[side, sink].append(("in", input_pin, output_pin, (side, driver)))
            neighbors[side, driver].append(("out", output_pin, input_pin, (side, sink)))

    # Split groups using both ends of each incident wire. The previous color is
    # part of the key, so classes can split but never merge.
    while True:
        sizes = Counter(colors.values())
        if max(sizes.values()) <= 2:
            break
        signatures = {}
        refined = {}
        for node, color in colors.items():
            adjacent = ()
            if sizes[color] > 2:
                adjacent = tuple(sorted((direction, own_pin, other_pin, colors[other])
                                        for direction, own_pin, other_pin, other in neighbors[node]))
            signature = (color, adjacent)
            refined[node] = signatures.setdefault(signature, len(signatures))
        colors = refined
        if len(signatures) == len(sizes):
            break

    actual_by_color = defaultdict(list)
    for uid in actual.nodes:
        actual_by_color[colors[1, uid]].append(uid)

    mapping = {}
    matched = set()
    for uid, identity in expected.nodes.items():
        candidates = actual_by_color[colors[0, uid]]
        if len(candidates) != 1 or candidates[0] in matched:
            raise EvidenceError(f"{describe(identity)}: repeated calls do not match unambiguously "
                                "by their labeled connections")
        mapping[uid] = candidates[0]
        matched.add(candidates[0])
    return mapping


def compare(expected: Diagram, actual: Diagram) -> list[str]:
    differences = []
    if expected.name != actual.name:
        differences.append(f"expected VI {expected.name!r}, found {actual.name!r}")
    expected_counts = Counter(expected.nodes.values())
    actual_counts = Counter(actual.nodes.values())
    for missing, inventory in ((True, expected_counts - actual_counts),
                               (False, actual_counts - expected_counts)):
        status = "missing" if missing else "unexpected"
        for identity, count in sorted(inventory.items()):
            differences.append(f"{status} {count} x {describe(identity)}")
    if differences:
        return differences

    expected_to_actual = match_nodes(expected, actual)
    actual_to_expected = {actual_uid: uid for uid, actual_uid in expected_to_actual.items()}

    def label(endpoint: Endpoint) -> str:
        uid, terminal = endpoint
        identity = expected.nodes[uid]
        instance = f" (expected uid {uid!r})" if expected_counts[identity] > 1 else ""
        return f"{describe(identity)}{instance} terminal {terminal!r}"

    actual_drivers = {(actual_to_expected[sink], input_pin): (actual_to_expected[driver], output_pin)
                      for (sink, input_pin), (driver, output_pin) in actual.drivers.items()}
    for sink in sorted(expected.drivers.keys() | actual_drivers.keys()):
        wanted = expected.drivers.get(sink)
        found = actual_drivers.get(sink)
        if wanted != found:
            wanted_label = label(wanted) if wanted else "unwired"
            found_label = label(found) if found else "unwired"
            differences.append(f"{label(sink)}: expected driver {wanted_label}, found {found_label}")

    actual_outputs = {(actual_to_expected[uid], terminal) for uid, terminal in actual.outputs}
    for endpoint in sorted(expected.outputs - actual_outputs):
        differences.append(f"{label(endpoint)}: missing output net")
    for endpoint in sorted(actual_outputs - expected.outputs):
        differences.append(f"{label(endpoint)}: unexpected output net")
    return differences


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("expected", type=Path, help="intended flat caller AIXML")
    parser.add_argument("actual", type=Path, help="saved caller AIXML export")
    args = parser.parse_args(argv)
    diagrams = []
    for path in (args.expected, args.actual):
        try:
            diagrams.append(read_diagram(path))
        except (OSError, ET.ParseError, ValueError, LookupError) as error:
            print(f"{path}: {error}", file=sys.stderr)
            return 1
    try:
        differences = compare(*diagrams)
    except EvidenceError as error:
        differences = [str(error)]
    if differences:
        for difference in differences:
            print(difference, file=sys.stderr)
        return 1
    print(f"Wire topology matches ({len(diagrams[0].drivers)} wired consumer terminals).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
