#!/usr/bin/env python3
r"""Restore misplaced or missing Call input wires from trusted authored AIXML.

    python scripts/aixml_repair_call_inputs.py trusted.xml candidate.xml
    python scripts/aixml_repair_call_inputs.py trusted.xml candidate.xml --out repaired.xml

Use a previously verified plan for the same caller and callee interfaces as
trusted.xml. For example, copy it to candidate.xml and swap two existing source
nets on a Call (X:left,Y:right becomes X:right,Y:left). The first command previews
the change. The second exclusively creates a separate XML file, even for a no-op.
Exit 0 on success, 1 on refusal or I/O error, 2 on CLI usage error.

Requires Python 3.9+. The supported subset is flat UTF-8 VI XML with explicit
outputs on producers and direct Call, Control, Constant or Indicator children.
The VI and its ordered elements must match apart from descriptions, formatting,
and Call input wires. Trailing directives and output wiring must match. Unknown
pins, unknown or ambiguous net producers, and Call cycles are refused.
The trusted Call input list supplies the pin names and intended wires. This is
an offline source repair. Verify the resulting VI and its behavior separately.
"""

from __future__ import annotations

import argparse
import difflib
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
import re
import sys
from xml.parsers import expat
from xml.sax.saxutils import escape


FLAT_ELEMENTS = {"Call", "Control", "Constant", "Indicator"}
WIRING_ATTRIBUTES = {"uid", "uid_parent", "inputs", "outputs", "target"}
UID = re.compile(r"[1-9][0-9]*|[A-Za-z_][A-Za-z0-9_.-]*")
ESCAPE = re.compile(r"\\([0-9a-fA-F]{2})")
BAD_ESCAPE = re.compile(r"\\(?![0-9a-fA-F]{2})")
ATTRIBUTE = re.compile(rb"""[ \t\r\n]+([^ \t\r\n=]+)[ \t\r\n]*=[ \t\r\n]*(?:"([^"]*)"|'([^']*)')""")


def terminal_map(value: str, where: str) -> dict[str, str]:
    """Split AIXML wire lists before decoding escaped separators."""
    terminals: dict[str, str] = {}
    seen: set[str] = set()
    for entry in value.split(",") if value else ():
        if entry.count(":") != 1 or BAD_ESCAPE.search(entry):
            raise ValueError(f"{where}: malformed terminal:net entry {entry!r}")
        pin, net = (ESCAPE.sub(lambda match: chr(int(match[1], 16)), part)
                    for part in entry.split(":"))
        if not pin.strip() or pin.casefold() in seen:
            raise ValueError(f"{where}: empty or duplicate pin {pin!r}")
        seen.add(pin.casefold())
        terminals[pin] = net
    return terminals


@dataclass
class CallInputs:
    pins: dict[str, str]
    value: str
    span: tuple[int, int]
    present: bool


@dataclass
class Plan:
    elements: list[tuple[str, dict[str, str]]]
    directives: list[bytes]
    calls: dict[str, CallInputs]


def inspect_plan(data: bytes) -> Plan:
    """Parse an authored plan and record byte locations of Call input values."""
    data.decode("utf-8")
    if b"\x00" in data:
        raise ValueError("expected UTF-8 XML")
    elements: list[tuple[str, dict[str, str]]] = []
    directives: list[bytes] = []
    calls: dict[str, CallInputs] = {}
    consumers: dict[str, dict[str, str]] = {}
    producers: dict[str, str] = {}
    uids = {"root"}
    depth = 0
    root_closed = False
    parser = expat.ParserCreate(encoding="UTF-8")

    def start(tag: str, attrs: dict[str, str]) -> None:
        nonlocal depth
        depth += 1
        if any(":" in key or key == "xmlns" for key in attrs):
            raise ValueError("namespaced XML is outside the supported subset")
        for key in attrs:
            if key.lower() in WIRING_ATTRIBUTES and key != key.lower():
                raise ValueError(f"{tag}: unsupported attribute spelling {key!r}")
        ignored = {"description", "inputs"} if tag == "Call" else {"description"}
        elements.append((tag, {key: value for key, value in attrs.items() if key not in ignored}))
        if depth == 1 and tag == "VI" and not {"inputs", "outputs"} & attrs.keys():
            return
        if depth != 2 or tag not in FLAT_ELEMENTS:
            raise ValueError(f"unsupported element or nesting: {tag}")

        uid = attrs.get("uid", "")
        if not UID.fullmatch(uid) or uid.casefold() in uids:
            raise ValueError(f"{tag}: missing, invalid or duplicate uid {uid!r}")
        uids.add(uid.casefold())
        where = f"{tag} {uid}"
        if attrs.get("uid_parent", "root") != "root":
            raise ValueError(f"{where}: expected root diagram parent")
        if tag in {"Call", "Indicator"}:
            consumers[uid] = terminal_map(attrs.get("inputs", ""), f"{where} inputs")
        elif "inputs" in attrs:
            raise ValueError(f"{where}: unsupported inputs attribute")

        if tag == "Call":
            if not attrs.get("target", "").strip():
                raise ValueError(f"{where}: missing target")
            offset = parser.CurrentByteIndex + len(b"<Call")
            span = (offset, offset)
            if "inputs" in attrs:
                # Expat locates the start tag. Consume each quoted attribute in
                # order so apparent attributes inside another value are ignored.
                match = ATTRIBUTE.match(data, offset)
                while match is not None and match[1] != b"inputs":
                    match = ATTRIBUTE.match(data, match.end())
                if match is None:
                    raise ValueError(f"{where}: could not locate inputs in source XML")
                span = match.span(2 if match[2] is not None else 3)
            calls[uid] = CallInputs(consumers[uid], attrs.get("inputs", ""), span, "inputs" in attrs)

        if tag == "Indicator":
            if "outputs" in attrs:
                raise ValueError(f"{where}: unsupported outputs attribute")
            return
        if "outputs" not in attrs:
            raise ValueError(f"{where}: explicit outputs are required")
        outputs = terminal_map(attrs["outputs"], f"{where} outputs")
        if tag in {"Control", "Constant"} and outputs.keys() - {"value"}:
            raise ValueError(f"{where}: expected a value output")
        for net in outputs.values():
            if net:
                if net in producers:
                    raise ValueError(f"{where}: duplicate producer for net {net!r}")
                producers[net] = uid

    def end(tag: str) -> None:
        nonlocal depth, root_closed
        depth -= 1
        root_closed = depth == 0

    def content(value: str) -> None:
        if value.strip():
            raise ValueError("unexpected XML text")

    def comment(value: str) -> None:
        if not root_closed:
            raise ValueError("comments before or inside VI are unsupported")
        start_index = parser.CurrentByteIndex
        directives.append(data[start_index:data.index(b"-->", start_index) + 3])

    def instruction(target: str, value: str) -> None:
        if not root_closed or target != "lvmcp":
            raise ValueError(f"unsupported processing instruction {target!r}")
        start_index = parser.CurrentByteIndex
        directives.append(data[start_index:data.index(b"?>", start_index) + 2])

    def doctype(*args: object) -> None:
        raise ValueError("DOCTYPE is unsupported")

    def declaration(version: str, encoding: str | None, standalone: int) -> None:
        if encoding and encoding.upper() != "UTF-8":
            raise ValueError("expected UTF-8 XML")

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = content
    parser.CommentHandler = comment
    parser.ProcessingInstructionHandler = instruction
    parser.StartDoctypeDeclHandler = doctype
    parser.XmlDeclHandler = declaration
    parser.Parse(data, True)
    if not calls:
        raise ValueError("no Call elements")

    dependencies: dict[str, set[str]] = {uid: set() for uid in calls}
    for uid, inputs in consumers.items():
        for pin, net in inputs.items():
            if not net:
                continue
            if net not in producers:
                raise ValueError(f"uid {uid} pin {pin!r}: unknown source net {net!r}")
            source = producers[net]
            if uid in calls and source in calls:
                dependencies[uid].add(source)
    try:
        tuple(TopologicalSorter(dependencies).static_order())
    except CycleError as error:
        raise ValueError(f"Call dependency cycle: {' -> '.join(error.args[1])}") from error

    return Plan(elements, directives, calls)


def repair(trusted: bytes, candidate: bytes) -> bytes:
    """Restore changed input values while preserving all other candidate bytes."""
    try:
        trusted_plan = inspect_plan(trusted)
    except (ValueError, expat.ExpatError) as error:
        raise ValueError(f"trusted plan: {error}") from error
    try:
        candidate_plan = inspect_plan(candidate)
    except (ValueError, expat.ExpatError) as error:
        raise ValueError(f"candidate: {error}") from error

    if (trusted_plan.elements != candidate_plan.elements
            or trusted_plan.directives != candidate_plan.directives):
        raise ValueError("candidate differs from trusted XML outside descriptions and Call inputs")

    parts: list[bytes] = []
    offset = 0
    for uid, actual in candidate_plan.calls.items():
        expected = trusted_plan.calls[uid]
        unknown = actual.pins.keys() - expected.pins.keys()
        if unknown:
            raise ValueError(f"Call {uid}: unknown candidate input pin(s) {sorted(unknown)!r}")
        if actual.pins == expected.pins:
            continue
        replacement = escape(expected.value, {
            '"': "&quot;", "'": "&apos;", "\t": "&#9;", "\n": "&#10;", "\r": "&#13;",
        }).encode("utf-8")
        if not actual.present:
            replacement = b' inputs="' + replacement + b'"'
        start_index, end_index = actual.span
        parts.extend((candidate[offset:start_index], replacement))
        offset = end_index
    return b"".join((*parts, candidate[offset:]))


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("trusted", type=Path, help="known-good authored AIXML")
    cli.add_argument("candidate", type=Path, help="authored AIXML to compare")
    cli.add_argument("--out", type=Path, help="new output file (default: preview only)")
    args = cli.parse_args()
    try:
        candidate = args.candidate.read_bytes()
        repaired = repair(args.trusted.read_bytes(), candidate)
        if args.out is not None:
            with args.out.open("xb") as output:
                output.write(repaired)
        if candidate == repaired:
            print("No Call input repairs needed.")
        else:
            diff = difflib.diff_bytes(
                difflib.unified_diff, candidate.splitlines(keepends=True),
                repaired.splitlines(keepends=True), fromfile=b"candidate.xml",
                tofile=b"repaired.xml",
            )
            for line in diff:
                sys.stdout.buffer.write(line)
                if not line.endswith((b"\n", b"\r")):
                    sys.stdout.buffer.write(b"\n\\ No newline at end of file\n")
    except (OSError, ValueError) as error:
        print(f"Call input repair refused: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
