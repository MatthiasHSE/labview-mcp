"""Deliver a copied project caller through the native array and typedef route."""
import hashlib
import json
import math
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import subprocess
import xml.etree.ElementTree as ET

from build_contract_wiring import build as build_wiring, checked_path, ports
from build_library_runner import ARRAY, ERROR, SETTINGS, build as build_runner


NO_ERROR = {"status": False, "code": 0, "source": ""}
PROFILE = {
    "samples[-]": ("inputs", ARRAY, "observed samples"),
    "settings": ("inputs", SETTINGS, "observed settings"),
    "error in": ("inputs", ERROR, "observed error in"),
    "scaled samples[-]": ("outputs", ARRAY, "observed scaled samples"),
    "out of range count[-]": ("outputs", "int32", "observed count"),
    "error out": ("outputs", ERROR, "observed error out"),
}
SETTINGS_FIELDS = ("gain[-]", "offset[-]", "lower limit[-]", "upper limit[-]")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def exact(value, path):
    return isinstance(value, str) and bool(value) and Path(value).resolve() == path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def integer(value):
    return type(value) is int and -(2 ** 31) <= value < 2 ** 31


def valid(value, kind):
    if kind == ARRAY:
        return isinstance(value, list) and all(number(item) for item in value)
    if kind == SETTINGS:
        return (isinstance(value, dict) and value.keys() == set(SETTINGS_FIELDS)
                and all(number(item) for item in value.values()))
    if kind == ERROR:
        return (isinstance(value, dict) and value.keys() == NO_ERROR.keys()
                and type(value["status"]) is bool and integer(value["code"])
                and isinstance(value["source"], str))
    return integer(value)


def error_literal(error):
    source = re.sub(r'[\\,\[\]{}"\r\n]', lambda match: f"\\{ord(match[0]):02X}", error["source"])
    status = str(error["status"]).lower()
    return f"[{status},{error['code']},{source}]"


def vectors(cases):
    require(isinstance(cases, list) and len(cases) >= 2, "Supply at least two typed cases")
    names = set()
    for case in cases:
        name = case["name"]
        require(isinstance(name, str) and name.strip() and name not in names,
                "Case names must be nonempty and unique")
        names.add(name)
        for key, side in (("inputs", "inputs"), ("expected", "outputs")):
            labels = {label: kind for label, (direction, kind, _) in PROFILE.items() if direction == side}
            require(case[key].keys() == labels.keys()
                    and all(valid(case[key][label], kind) for label, kind in labels.items()),
                    f"{name}: {key} must supply all declared typed values")
        error_literal(case["inputs"]["error in"])
    require(any(case["inputs"] != cases[0]["inputs"] for case in cases[1:]),
            "Supply at least two distinct typed inputs")
    return cases


def reject_reparse(path):
    try:
        attrs = path.lstat().st_file_attributes
    except FileNotFoundError:
        return
    require(not attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT, f"Reparse point in fixture: {path}")


def fixture_files(seed, contract, binding, builder):
    root = seed.parent

    def local(value, suffix, *, exists=True):
        relative = PureWindowsPath(value)
        require(not relative.anchor and ".." not in relative.parts and ":" not in str(relative),
                f"Expected a local project path: {value}")
        lexical = root
        for part in relative.parts:
            lexical = lexical / part
            reject_reparse(lexical)
        return checked_path(root, value, suffix, exists=exists)

    selected = [entry for entry in contract["vis"]
                if entry.get("builder") == builder and entry.get("kind", "new") == "new"]
    require(len(selected) == 1, "The selected builder must declare one new caller")
    caller = local(selected[0]["path"], ".vi", exists=False)
    require(local(contract["project"], ".lvproj") == seed,
            "The seed project differs from the contracted project")
    require(binding["typedefTerminal"] == "settings", "This runner requires the settings typedef")
    owner = local(binding["ownerPath"], ".lvlib")
    typedef = local(binding["typedefPath"], ".ctl")
    existing = {local(entry["path"], ".vi") for entry in contract["vis"]
                if entry.get("kind") == "existing"}
    require(all(entry.get("kind") == "existing" or entry is selected[0] for entry in contract["vis"]),
            "Only the selected caller may be new")
    files = {seed, owner, typedef, *existing}
    require(caller not in files, "The generated caller overlaps a seed dependency")

    # LabVIEW project and library XML prefix local URLs with a synthetic "../".
    # Allow only explicit, copied declarations after removing that prefix.
    for container in (seed, owner):
        for item in ET.parse(container).iter():
            url = item.get("URL")
            if url is None:
                continue
            relative = PureWindowsPath(url[3:] if url.startswith("../") else url)
            require(not relative.anchor and ".." not in relative.parts and ":" not in str(relative),
                    f"External LabVIEW project or library URL: {url}")
            lexical = container.parent
            for part in relative.parts:
                lexical = lexical / part
                reject_reparse(lexical)
            target = lexical.resolve()
            require(target in files or (container == seed and target == caller),
                    f"Undeclared LabVIEW project or library URL: {url}")

    return sorted(files), caller.relative_to(root)


def verify_detail(detail, label, expected, kind):
    root = ET.fromstring(detail["xml"])
    tags = {ARRAY: "Array", SETTINGS: "Cluster", ERROR: "Cluster", "int32": "I32"}
    tag = tags[kind]
    require(detail["problem"] is None and detail["type"] == root.tag == tag
            and root.findtext("Name") == label and valid(detail["value"], kind)
            and detail["value"] == expected, f"{label}: expected typed value {expected!r}, got {detail['value']!r}")
    if kind == ARRAY:
        elements = [child.tag for child in root if child.tag not in ("Name", "Dimsize")]
        require(root.findtext("Dimsize") == str(len(expected))
                and elements == ["DBL"] * max(1, len(expected)), f"{label}: wrong native array type")
    if kind in (SETTINGS, ERROR):
        elements = [(child.findtext("Name"), child.tag) for child in root
                    if child.tag not in ("Name", "NumElts")]
        fields = ([(name, "DBL") for name in SETTINGS_FIELDS] if kind == SETTINGS else
                  [("status", "Boolean"), ("code", "I32"), ("source", "String")])
        require(elements == fields and root.findtext("NumElts") == str(len(fields)),
                f"{label}: wrong native cluster shape")


def deliver(args, write_json, interface, check_caller):
    mcp, contract_file, binding_file, cases_file = (path.resolve(strict=True) for path in
                                                  (args.mcp, args.contract, args.binding, args.cases))
    for component in (args.project.absolute(), *args.project.absolute().parents):
        reject_reparse(component)
    seed = args.project.resolve(strict=True)
    require(seed.is_file() and seed.suffix.lower() == ".lvproj", "Supply a seed .lvproj file")
    output = args.output.resolve()
    require(not output.is_relative_to(seed.parent), "Output must be outside the seed project directory")
    contract, binding, cases = read(contract_file), read(binding_file), vectors(read(cases_file))
    files, caller_relative = fixture_files(seed, contract, binding, args.builder)
    output.mkdir()
    fixture, helpers = output / "fixture", output / "helpers"
    fixture.mkdir()
    helpers.mkdir()
    before_hashes = {path: digest(path) for path in files}
    previous_caller = seed.parent / caller_relative
    if previous_caller.is_file():
        before_hashes[previous_caller] = digest(previous_caller)
    copied = {}
    for path in files:
        target = fixture / path.relative_to(seed.parent)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        require(digest(target) == before_hashes[path], f"Seed changed while copying {path}")
        copied[target] = before_hashes[path]
    write_json(output / "seed-sha256.json", {str(path): value for path, value in before_hashes.items()})
    write_json(output / "cases.json", cases)
    write_json(output / "binding.json", binding)
    project = fixture / seed.name
    contract["root"] = str(fixture)
    authored = output / "build-contract.json"
    write_json(authored, contract)

    env = os.environ.copy()
    for variable, folder in (("LABVIEWMCP_CACHE_DIR", "runtime-cache"), ("TEMP", "runtime-temp"),
                             ("TMP", "runtime-temp")):
        path = output / folder
        path.mkdir(exist_ok=True)
        env[variable] = str(path)

    def invoke(stage, arguments, timeout):
        print(stage, flush=True)
        with (output / f"{stage}.log").open("xb") as stdout, (output / f"{stage}.stderr.log").open("xb") as stderr:
            try:
                reply = subprocess.run([str(mcp), *arguments], cwd=mcp.parent, env=env,
                                       stdout=stdout, stderr=stderr, timeout=timeout)
            except subprocess.TimeoutExpired as error:
                raise ValueError(f"{stage} timed out. Inspect logs and reconcile LabVIEW state before retrying.") from error
        require(reply.returncode == 0, f"{stage}: CLI exit {reply.returncode}; inspect evidence")
        return (output / f"{stage}.log").read_text(encoding="utf-8-sig")

    def call(stage, name, *, key="ok", raw=False, wall_timeout=90, **kwargs):
        packet = output / f"{stage}.args.json"
        defaults = {} if name in {"lvai_labview_state", "lvai_close_active_project"} else {
            "backend": "pylabview", "timeoutSeconds": 45}
        write_json(packet, {**defaults, **kwargs})
        text = invoke(stage, ["--call", name, "--args", str(packet)], wall_timeout)
        if raw:
            return text
        answer = json.loads(text)
        if key:
            require(answer.get(key) is True and not answer.get("skipped"), f"{stage}: unsuccessful result")
        return answer

    version = invoke("mcp-version", ["--version"], 30)
    require(re.search(r"^LabVIEW MCP " + re.escape(args.version) + r"(?=\s|$)", version, re.M),
            "Pinned MCP version did not match")

    planned = call("plan", "lvai_check_build_contract", mode="plan", contractPath=str(authored),
                   forBuilder=args.builder)
    require(exact(planned["root"], fixture), "Planner did not use the copied fixture")
    entries = planned["slice"]["vis"]
    for entry in entries:
        declared = ports(entry, planned["slice"]["types"])
        require({name: port[:2] for name, port in declared.items()} ==
                {name: port[:2] for name, port in PROFILE.items()},
                "The typed runner requires the six array/settings/error scaling terminals")
    build_wiring(planned, binding, helpers)
    native = read(helpers / "native-inputs.json")
    caller, callee, owner, typedef = (Path(native[key]) for key in
                                    ("caller path", "callee path", "library path", "typedef path"))
    require(exact(native["project path"], project) and caller == fixture / caller_relative
            and {callee, owner, typedef} <= copied.keys(), "Native packet escaped the copied fixture")

    helper = helpers / "native-wire.vi"
    runner = helpers / "Samples Held Project Runner.vi"
    runner_xml = runner.with_suffix(".xml")
    runner_xml.write_text(build_runner(), encoding="utf-8")
    for stage, xml, vi in (("compose-caller", helpers / "caller.xml", caller),
                           ("compose-wire-helper", helper.with_suffix(".xml"), helper),
                           ("compose-runner", runner_xml, runner)):
        result = call(stage, "lvai_convert_aixml_to_vi", key=None, wall_timeout=145, timeoutSeconds=100,
                      viPath=str(vi), aiXmlFilePath=str(xml), openVI=False, checkExecutable=False)
        require(type(result["errorCode"]) is int and result["errorCode"] == 0
                and result["viExisted"] is False and result["viExistsNow"] is True and result["sourceOnly"] is True
                and exact(result["viPath"], vi) and vi.is_file() and vi.stat().st_size,
                f"{stage}: fresh composition failed")

    def state(stage):
        result = call(stage, "lvai_labview_state", cpuSampleSeconds=1, screenshots=False)
        require(result["labviewProcesses"] == "one" and not result["unsaved"] and not result["possibleDialogs"],
                f"{stage}: expected one LabVIEW with no unsaved changes or dialogs")
        return result

    def open_project(stage):
        answer = call(stage, "lvai_open_file", key=None, projectPath=str(project), timeoutSeconds=20)
        require(type(answer["errorCode"]) is int and answer["errorCode"] == 0
                and answer["projectBecameActive"] is True and exact(answer["activeProjectPath"], project),
                f"{stage}: exact project did not become active")

    def close_project(stage):
        answer = call(stage, "lvai_close_active_project", key=None, projectPath=str(project))
        require(type(answer["errorCode"]) is int and answer["errorCode"] == 0 and answer["closed"] is True,
                f"{stage}: guarded project close failed")

    qualified = f"{owner.name}:{callee.name}"

    def graph(stage, save):
        answer = call(stage, "lvai_run_vi_and_read_values", viPath=str(helper),
                      inputsJson=json.dumps({**native, "place and wire": str(save).lower()}),
                      closePanelAfterRun=True)
        require(exact(answer["viPath"], helper) and answer["finished"] is True
                and answer["ran"] is True and answer["aborted"] is False, f"{stage}: helper did not finish")
        require(all(detail["problem"] is None for detail in answer["values"].values()),
                f"{stage}: helper returned an unreadable value")
        values = {name: detail["value"] for name, detail in answer["values"].items()}
        paths = {"observed project path": project, "observed caller path": caller,
                 "resolved callee path": callee, "resolved library path": owner,
                 "resolved typedef path": typedef, "caller typedef path": typedef}
        checks = {"qualified callee name": qualified, "connect outcome": NO_ERROR, "typedef kind": 1, "caller typedef kind": 1, "initial subvi count": 0 if save else 1,
                  "final subvi count": 1, "verified edges": len(PROFILE), "settings coercion": False,
                  "settings wire broken": False, "settings exact native endpoints": True,
                  "save attempted": save, "error out": NO_ERROR}
        for key, expected in checks.items():
            require(type(values[key]) is type(expected) and values[key] == expected, f"{stage}: wrong {key}")
        for key, target in paths.items():
            require(exact(values[key], target), f"{stage}: wrong {key}")

    def execute(target, prefix, qualified):
        inputs = []
        for case in cases:
            values = case["inputs"]
            inputs.append({"project path": str(project), "vi path": str(target),
                           "samples": json.dumps(values["samples[-]"]),
                           "settings": json.dumps([values["settings"][field] for field in SETTINGS_FIELDS]),
                           "target error": error_literal(values["error in"]), "error in": error_literal(NO_ERROR)})
        answer = call(prefix + "-run", "lvai_run_vi_and_read_values", viPath=str(runner),
                      inputSetsJson=json.dumps(inputs), closePanelAfterRun=True, includeXml=True)
        count = len(cases)
        require(exact(answer["viPath"], runner) and answer["sets"] == answer["runsDone"] == count
                and answer["runsFailed"] == 0 and answer.get("nextSet") is None
                and len(answer["runs"]) == count, f"{prefix}: partial run or incorrect runner")
        for index, (case, item) in enumerate(zip(cases, answer["runs"])):
            step = f"{prefix} / {case['name']}"
            require(item["ok"] is True and type(item["set"]) is int and item["set"] == index
                    and item["inputs"] == inputs[index], f"{step}: incorrect input dispatch")
            details = item["valueDetails"]
            values = {name: row["value"] for name, row in details.items()}
            context = values["project application context"]
            require(exact(values["observed project path"], project) and exact(values["observed vi path"], target)
                    and isinstance(context, str) and context and context == values["vi application context"]
                    and values["mutation started"] is True
                    and values["observed vi name"] == qualified and values["same application?"] is True
                    and values["input readback completed"] is True and values["run completed"] is True,
                    f"{step}: wrong target or incomplete held run")
            for label, (direction, kind, observed) in PROFILE.items():
                expected = case["inputs" if direction == "inputs" else "expected"][label]
                try:
                    verify_detail(details[observed], observed, expected, kind)
                except (KeyError, ValueError, ET.ParseError) as error:
                    raise ValueError(f"{step}: {error}") from error
            verify_detail(details["error out"], "error out", NO_ERROR, ERROR)

    before = state("state-before")
    open_project("open-fixture")
    graph("place-bind-wire-save", True)
    close_project("close-after-save")
    open_project("reopen-fixture")
    graph("verify-saved-graph", False)
    pane = planned["slice"]["panePattern"]
    for vi, prefix, name in ((caller, "caller", caller.name), (callee, "callee", qualified)):
        entry = next(entry for entry in entries if exact(entry["fullPath"], vi))
        expected = sorted(("Control" if side == "inputs" else "Indicator", label, kind, slot, flag)
                          for label, (side, kind, slot, flag) in ports(entry, planned["slice"]["types"]).items())
        measured = call(prefix + "-pane", "lvai_connector_pane", viPath=str(vi), raw=True)
        require(re.search(r"connector pane pattern " + str(pane) + r"\b", measured), f"{prefix}: wrong pane")
        saved = output / f"{prefix}-saved.xml"
        exported = call(prefix + "-export", "lvai_convert_vi_to_aixml", key="xmlWritten", viPath=str(vi),
                        aiXmlFilePath=str(saved), returnContent=False)
        require(type(exported["errorCode"]) is int and exported["errorCode"] == 0
                and exact(exported["xmlPath"], saved) and exported["fromCache"] is False,
                f"{prefix}: saved export was not fresh")
        root = ET.parse(saved).getroot()
        require(root.attrib["_name"] == name and interface(root) == expected, f"{prefix}: wrong saved interface")
        if vi == caller:
            check_caller(root, qualified)
            edge = root.find("Call")
            links = re.findall(r'<\?lvmcp calllink uid="([^"]+)" tp="([^"]+)" path="([^"]+)"\?>',
                               saved.read_text(encoding="utf-8-sig"))
            require(len(links) == 1 and links[0][:2] == (edge.attrib["uid"], "1")
                    and links[0][2] == "|" + "|".join(callee.relative_to(owner.parent).parts),
                    "Saved caller does not link to the copied callee")
        executable = call(prefix + "-exec", "lvai_exec_state", viPath=str(vi))
        require(type(executable["execState"]) is int and executable["execState"] == 1
                and exact(executable["viPath"], vi) and executable["broken"] is False
                and executable["couldNotOpen"] is False, f"{prefix}: saved VI is not executable")
        execute(vi, prefix, name)

    images = output / "caller-diagrams"
    images.mkdir()
    render = call("caller-render", "lvai_render_diagrams", viPaths=str(caller), outputDirectory=str(images))
    require(render["requested"] == render["rendered"] == 1 and render["failed"] == 0
            and len(render["results"]) == 1, "Saved caller diagram render did not complete")
    item = render["results"][0]
    diagrams = [Path(path).resolve(strict=True) for path in item["diagrams"]]
    require(exact(item["viPath"], caller) and item["rendered"] is True and diagrams
            and item["diagramCount"] == len(diagrams)
            and all(path.is_relative_to(images) and path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" for path in diagrams),
            "Saved caller diagram render did not yield the expected PNG files")

    close_project("close-fixture")
    after = state("state-after")
    require(before["labview"][0]["pid"] == after["labview"][0]["pid"]
            and {w["title"] for w in before["windows"]} == {w["title"] for w in after["windows"]},
            "LabVIEW session preservation needs review")
    require(all(digest(path) == value for path, value in before_hashes.items()), "Seed files changed")
    require(all(digest(path) == value for path, value in copied.items()),
            "Copied project or library dependencies changed")
    write_json(output / "accepted.json", {"mcp": args.version, "project": str(project), "caller": str(caller),
                                         "callee": str(callee), "typedef": str(typedef),
                                         "casesPerVi": len(cases), "callerSha256": digest(caller),
                                         "calleeSha256": digest(callee), "projectSha256": digest(project)})
