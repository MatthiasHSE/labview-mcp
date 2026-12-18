"""Emit a one-call scaffold and native wiring helper from a checked builder slice."""
import json
from pathlib import Path, PureWindowsPath
import re
from xml.etree import ElementTree as ET

from build_library_native_helper import emit

SIMPLE_TYPES = {"int32", "double", "array{double}", "cluster{bool.status,int32.code,string.source}"}
DOUBLE_CLUSTER = re.compile(r"cluster\{double\.[A-Za-z0-9 _\[\]-]+(?:,double\.[A-Za-z0-9 _\[\]-]+)*\}")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def checked_path(root, value, suffix, *, exists=True):
    relative = PureWindowsPath(value)
    check(not relative.anchor and ".." not in relative.parts, f"Expected a project-relative path: {value}")
    result = root.joinpath(*relative.parts).resolve()
    check(result.is_relative_to(root) and result.suffix.lower() == suffix,
          f"Expected a {suffix} path inside the project root: {value}")
    check(not exists or result.is_file(), f"File does not exist: {result}")
    return result


def ports(entry, types):
    result = {}
    slots = set()
    for side in ("inputs", "outputs"):
        for terminal in entry[side]:
            name = terminal["name"]
            slot = terminal["conIdx"]
            literal = terminal["type"]
            flag = terminal["connection"]
            check(isinstance(name, str) and name.strip() and not any(char in name for char in ":,\\\r\n"),
                  "Terminal names must be nonempty and unambiguous in AIXML")
            check(name not in result and type(slot) is int and slot >= 0 and slot not in slots,
                  f"Duplicate or invalid connector declaration: {name}")
            if literal.startswith("@"):
                literal = types[literal[1:]]
            check(isinstance(literal, str) and (literal in SIMPLE_TYPES or DOUBLE_CLUSTER.fullmatch(literal)),
                  f"Unsupported terminal type: {name}")
            check(flag in ("required", "recommended", "optional"), f"Invalid connection flag: {name}")
            result[name] = (side, literal, slot, flag)
            slots.add(slot)
    return result


def skeleton_labels(skeleton, side):
    text = skeleton.get(side)
    if text is None:
        return set()
    labels = text.split(",")
    check(all(label.endswith(":") and len(label) > 1 and label.count(":") == 1 for label in labels),
          f"Expected unbound {side} in the Call skeleton")
    result = {label[:-1] for label in labels}
    check(len(result) == len(labels), f"Duplicate {side} in the Call skeleton")
    return result


def build(plan, binding, out):
    check(plan.get("ok") is True and plan.get("mode") == "plan" and plan.get("errors") == [],
          "Expected a successful build-contract plan")
    slice_ = plan["slice"]
    new = [vi for vi in slice_["vis"] if vi.get("kind", "new") == "new"]
    check(len(new) == 1 and not new[0].get("owner"), "Expected exactly one new loose caller in the slice")
    caller = new[0]
    check(len(caller.get("calls", [])) == 1, "Expected exactly one declared caller-to-callee relationship")
    qualified = caller["calls"][0]
    owners = [vi for vi in slice_["vis"] if vi.get("kind") == "existing" and vi["callAs"] == qualified]
    check(len(owners) == 1, "Include the exact existing callee in this builder slice")
    callee = owners[0]
    skeleton = ET.fromstring(slice_["callSkeletons"][qualified])
    check(skeleton.tag == "Call" and not list(skeleton) and skeleton.get("uid_parent") == "root"
          and set(skeleton.attrib) <= {"target", "inputs", "outputs", "uid", "uid_parent"}
          and skeleton.get("target") == qualified.replace(":", r"\3A"),
          "Expected one non-polymorphic root Call skeleton for the declared callee")

    root = Path(plan["root"])
    check(root.is_absolute() and root.is_dir(), "Planner must supply an existing absolute project root")
    root = root.resolve()
    project = checked_path(root, slice_["project"], ".lvproj")
    caller_path = checked_path(root, caller["path"], ".vi", exists=False)
    callee_path = checked_path(root, callee["path"], ".vi")
    check(Path(caller["fullPath"]).resolve() == caller_path and Path(callee["fullPath"]).resolve() == callee_path,
          "Planner full paths do not match the declarations")
    check(caller_path.parent.is_dir() and not caller_path.exists(), "Expected a fresh caller VI path")

    check(set(binding) == {"ownerPath", "typedefPath", "typedefTerminal", "typedefKind", "defaults"},
          "Unexpected or missing native binding metadata")
    owner = checked_path(root, binding["ownerPath"], ".lvlib")
    typedef = checked_path(root, binding["typedefPath"], ".ctl")
    check(owner.name == callee.get("owner") and qualified == f"{owner.name}:{callee_path.name}",
          "Binding owner does not match the checked library member")
    label, kind = binding["typedefTerminal"], binding["typedefKind"]
    check(type(kind) is int and kind == 1, "Only native typedef kind 1 is supported")

    types = slice_["types"]
    caller_ports, callee_ports = ports(caller, types), ports(callee, types)
    check(caller_ports.keys() == callee_ports.keys(), "Caller and callee must declare the same labels")
    for name, spec in caller_ports.items():
        check(spec[:2] == callee_ports[name][:2], f"Port direction or structural type mismatch: {name}")
    for side in ("inputs", "outputs"):
        check(skeleton_labels(skeleton, side) == {n for n, s in callee_ports.items() if s[0] == side},
              f"Unexpected {side} in Call skeleton")
    for edge in caller.get("wiring", []):
        name = edge.get("indicator")
        check(name in caller_ports and caller_ports[name][0] == "outputs"
              and edge == {"sourceCallee": qualified, "sourceOutput": name, "indicator": name},
              "Only same-name subVI output to root indicator wiring expectations are supported")
    check(label in caller_ports and caller_ports[label][0] == "inputs",
          "Native typedef binding must name a declared input")
    defaults = binding["defaults"]
    check(isinstance(defaults, dict) and defaults.keys() == caller_ports.keys()
          and all(isinstance(value, str) for value in defaults.values()),
          "Supply one AIXML default literal per port")
    pane = slice_["panePattern"]
    check(type(pane) is int and pane > 0, "The builder slice must specify a connector pane pattern")

    scaffold, helper, request = [out / file for file in ("caller.xml", "native-wire.xml", "native-inputs.json")]
    check(out.is_dir() and not any(file.exists() or file.is_symlink() for file in (scaffold, helper, request)),
          "Require an existing output directory with fresh output paths")
    vi = ET.Element("VI", _name=caller_path.name, description=caller.get("purpose", "Contract-driven caller."))
    for i, (name, (side, literal, slot, flag)) in enumerate(caller_ports.items(), start=100):
        ET.SubElement(vi, "Control" if side == "inputs" else "Indicator", _name=name,
                      type=literal, value=defaults[name], conIdx=str(slot),
                      connection=flag, uid=str(i), uid_parent="root")
    ET.indent(vi)
    native_inputs = {
        "project path": str(project), "caller path": str(caller_path), "callee path": str(callee_path),
        "library path": str(owner), "typedef path": str(typedef), "place and wire": "true",
        "error in": "[false,0,]",
    }
    emit(helper, qualified_callee=qualified,
         ports=tuple((n, spec[0] == "inputs") for n, spec in caller_ports.items()),
         typedef_label=label, typedef_kind=kind)
    with scaffold.open("x", encoding="utf-8") as target:
        target.write(ET.tostring(vi, encoding="unicode") + f'\n<?lvmcp pane="{pane}"?>\n')
    with request.open("x", encoding="utf-8") as target:
        json.dump(native_inputs, target, indent=2)
        target.write("\n")
