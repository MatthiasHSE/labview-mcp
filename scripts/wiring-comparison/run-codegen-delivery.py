"""Generate and validate one native array/typedef caller in a copied LabVIEW project."""
import argparse
import json
from pathlib import Path
import sys


def require(condition, message):
    if not condition:
        raise ValueError(message)


def write_json(path, value):
    with path.open("x", encoding="utf-8") as file:
        json.dump(value, file, indent=2, allow_nan=False)
        file.write("\n")


def interface(root):
    return sorted(
        (port.tag, port.attrib["_name"], port.attrib["type"], int(port.attrib["conIdx"]),
         port.attrib["connection"])
        for port in root
        if port.tag in ("Control", "Indicator")
    )


def wires(spec):
    nets = [tuple(net.split(":", 1)) for net in spec.split(",")]
    require(len(set(nets)) == len(nets), "Saved Call has duplicate wire endpoints")
    return set(nets)


def check_caller(root, qualified_name):
    calls = root.findall("Call")
    require(len(calls) == 1 and calls[0].get("target") == qualified_name,
            "Saved caller does not have the one expected direct Call")
    call = calls[0]
    uid = call.attrib["uid"]
    inputs = {(port.attrib["_name"], port.attrib["uid"] + ".value")
              for port in root.findall("Control")}
    outputs = {(port.attrib["_name"], uid + "." + port.attrib["_name"])
               for port in root.findall("Indicator")}
    require(wires(call.attrib["inputs"]) == inputs and wires(call.attrib["outputs"]) == outputs,
            "Saved Call terminal names or wire sources differ")
    for port in root.findall("Indicator"):
        require(wires(port.attrib["inputs"]) == {("value", uid + "." + port.attrib["_name"])},
                f"Wrong wire to {port.attrib['_name']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("typed",), default="typed")
    parser.add_argument("--mcp", required=True, type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--project", required=True, type=Path, help="seed .lvproj")
    parser.add_argument("--contract", required=True, type=Path)
    parser.add_argument("--binding", required=True, type=Path, help="typedef binding sidecar")
    parser.add_argument("--cases", required=True, type=Path, help="typed input/output vectors")
    parser.add_argument("--builder", required=True, help="build-contract builder")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    # LabVIEW MCP's embedded Python can omit the script directory.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from typed_codegen_delivery import deliver

    deliver(args, write_json, interface, check_caller)


if __name__ == "__main__":
    main()
