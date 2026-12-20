"""Write a synthetic two-VI numerical call fixture with controlled connector mutations."""
import argparse
from pathlib import Path
import xml.etree.ElementTree as ET


LEAF = "Evaluate Operands.vi"
CALLER = "Run Operand Check.vi"
ERROR = "cluster{bool.status,int32.code,string.source}"
INPUTS = [
    ("Left Operand", 11, "required", "20"),
    ("Right Operand", 10, "required", "3"),
    ("Optional Bias", 9, "optional", "4"),
    ("Recommended Bias", 7, "recommended", "9"),
]
CASES = {
    "passing": {"calculated": 25, "native_executable": True},
    "missing required explicit": {"calculated": None, "native_executable": False},
    "missing required omitted": {"calculated": None, "native_executable": False},
    "optional and recommended omitted": {"calculated": 30, "native_executable": True},
    "swapped required operands": {"calculated": -9, "native_executable": True},
}


def add(root, tag, uid, **attrs):
    return ET.SubElement(root, tag, uid=str(uid), uid_parent="root", **attrs)


def control(root, name, uid, slot, kind, value, connection="required", wired=True):
    add(root, "Control", uid, _name=name, type=kind, value=value,
        conIdx=str(slot), connection=connection, outputs=f"value:{uid}.value" if wired else "value:")
    return f"{uid}.value"


def indicator(root, name, uid, slot, kind, value, net):
    add(root, "Indicator", uid, _name=name, type=kind, value=value,
        conIdx=str(slot), connection="recommended", inputs=f"value:{net}")


def binary(root, uid, op, pin, x, y):
    result = f"{uid}.{pin}"
    add(root, "Node", uid, _name=op, inputs=f"x:{x},y:{y}", outputs=f"{pin}:{result}")
    return result


def leaf():
    root = ET.Element("VI", _name=LEAF, description="Subtract right from left and add both biases.")
    nets = [control(root, name, 4200 + i, slot, "double", value, connection)
            for i, (name, slot, connection, value) in enumerate(INPUTS)]
    error = control(root, "error in", 4204, 8, ERROR, "[false,0,]")
    delta = binary(root, 4210, "Subtract", "x-y", *nets[:2])
    biased = binary(root, 4211, "Add", "x+y", delta, nets[2])
    total = binary(root, 4212, "Add", "x+y", biased, nets[3])
    indicator(root, "Result", 4220, 3, "double", "0", total)
    indicator(root, "error out", 4221, 0, ERROR, "[false,0,]", error)
    return root


def caller(case):
    root = ET.Element("VI", _name=CALLER, description="Forward synthetic inputs and return the subVI result.")
    values = ("20", "3", "2", "6")
    disconnected = set()
    if case.startswith("missing required"):
        disconnected.add("Left Operand")
    elif case.startswith("optional"):
        disconnected.update(("Optional Bias", "Recommended Bias"))
    net_by_name = {
        name: control(root, name, 4200 + i, slot, "double", values[i], wired=name not in disconnected)
        for i, (name, slot, _, _) in enumerate(INPUTS)
    }
    error = control(root, "error in", 4204, 8, ERROR, "[false,0,]")
    if case == "swapped required operands":
        net_by_name["Left Operand"], net_by_name["Right Operand"] = net_by_name["Right Operand"], net_by_name["Left Operand"]
    if case == "missing required explicit":
        net_by_name["Left Operand"] = ""
    else:
        for name in disconnected:
            del net_by_name[name]
    net_by_name["error in"] = error
    add(root, "Call", 4210, target=LEAF, inputs=",".join(f"{name}:{net}" for name, net in net_by_name.items()),
        outputs="Result:4210.Result,error out:4210.error out")
    indicator(root, "Result", 4220, 3, "double", "0", "4210.Result")
    indicator(root, "error out", 4221, 0, ERROR, "[false,0,]", "4210.error out")
    return root


def write(directory):
    directory.mkdir()
    for case in CASES:
        folder = directory / case
        folder.mkdir()
        for filename, tree in ((LEAF, leaf()), (CALLER, caller(case))):
            ET.indent(tree, space="  ")
            (folder / Path(filename).with_suffix(".xml")).write_text(
                ET.tostring(tree, encoding="unicode") + "\n", encoding="utf-8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("work", type=Path, help="New folder to receive AIXML fixtures")
    write(cli.parse_args().work)
