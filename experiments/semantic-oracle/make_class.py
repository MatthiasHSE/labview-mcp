"""Write a .lvclass from nothing but files, no LabVIEW and no project: name, parent, scalar fields with
defaults, members. The private data control is composed as the file route of lvai_add_class_field does it
(scripts/pylv-class-add-fields.py) onto the one of a class LabVIEW made, renamed; the history
(NI.LVClass.Geneology) gets the single entry its layout in src/LabVIEWMCP/Infra/ClassGeneology.cs asks for."""
import xml.etree.ElementTree as ET
import html, importlib.util, json, os, re, shutil, struct, subprocess, sys, tempfile, uuid, zlib
from xml.sax.saxutils import escape, quoteattr

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "..", "..", "tests", "LabVIEWMCP.Tests", "Fixtures")
DONOR, EMPTY = (os.path.join(FIXTURES, *p) for p in (("add-class-field", "Pump-1.0.0.1.lvclass"), ("classprop", "FastMotor", "FastMotor.lvclass")))
SCRIPTS = os.path.join(HERE, "..", "..", "scripts")
CTL = re.compile(r'(FlattenedPrivateDataCTL" Type="Bin">)([^<]*)(<)')
GEN = re.compile(r'(Geneology" Type="Xml"><String>\s*<Name></Name>\s*<Val>)([^<]*)(<)')


def module(name, file):
    s = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, file)); m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
    return m


def block(b, kind):
    """The first section of a block type of a resource file (RsrcMap.Blocks)."""
    u = lambda at: struct.unpack_from(">I", b, at)[0]
    info, data = u(16), u(24); table = info + u(info + 44)
    for i in range(u(table) + 1):
        e = table + 4 + 12 * i
        if b[e:e + 4] == kind:
            at = data + u(table + u(e + 8) + 12)
            return b[at + 4:at + 4 + u(at)]


def pascal(*names):
    return struct.pack(">I", len(names)) + b"".join(bytes([len(n)]) + n.encode("latin-1") for n in names)


def pad(b, n): return b + b"\0" * (-len(b) % n)


def history(ctl, name, parent, defaults, version):
    raw = zlib.decompress(block(ctl, b"VCTP")[4:]); types, at = [], 4
    for _ in range(struct.unpack_from(">I", raw)[0]):
        n = struct.unpack_from(">H", raw, at)[0]; types.append(raw[at:at + n]); at += n
    td = next(t for t in types if t[3] == 0xF1); at = 12
    for _ in range(struct.unpack_from(">I", td, 8)[0]): at += 1 + td[at]
    k = struct.unpack_from(">H", td, at + 4)[0]; own = bytearray(td); entry = []
    for i in range(k):
        entry.append(types[struct.unpack_from(">H", td, at + 6 + 2 * i)[0]]); struct.pack_into(">H", own, at + 6 + 2 * i, i)
    b = pad(pascal(name + ".lvclass"), 2) + b"PTH0" + bytes(8); b = pad(b, 4) + struct.pack(">I", 1)
    b += struct.pack(">4H", *map(int, version.split("."))) + b"\0" + struct.pack(">I", k + 1) + b"".join(entry) + bytes(own)
    b += struct.pack(">HHI", 1, k, k) + b"\xff" * 4 * k + defaults; b = pad(b, 4)
    b = pad(b + pascal(parent + ".lvclass" if parent else "LabVIEW Object"), 2)
    return b + b"PTH0" + bytes(8) + bytes.fromhex("26008000") + bytes(11)


FLAT = {"int8": ">b", "int16": ">h", "int32": ">i", "int64": ">q", "uint8": ">B", "uint16": ">H", "uint32": ">I", "uint64": ">Q", "double": ">d", "single": ">f", "bool": ">B"}


is_obj = lambda t: isinstance(t, (list, tuple)) and t[0] == "obj"       # ["obj", class]: a field holding an object


def flat(t, v):
    if is_obj(t):       # the class's default object: one level, its name, version 0.0.0.0, no data (43 of NI's classes, 2026-12-25)
        n = pascal(t[1] + ".lvclass")[4:] + b"\0"; return struct.pack(">I", 1) + pad(bytes([len(n)]) + n, 4) + bytes(8)
    if t == "string": return struct.pack(">I", len(v)) + v.encode("latin-1")
    return struct.pack(FLAT[t], v)


def make(folder, name, parent, fields, members, compose, scripts, faces=(), props=(), iface=False):
    """fields [[name, type, value, literal]]; members [[file, scope]]; faces the interfaces it implements; props
    [[property, read VI, write VI]] of the members; iface: an interface, which has no data; compose(xml, vi) runs the composer."""
    if iface: return interface(folder, name, faces, members)
    more = (faces, props)
    sys.path[:0] = [p for p in (scripts, os.path.dirname(scripts)) if p not in sys.path]
    import lvheap
    pd, add = module("pd", "pylv-class-privatedata.py"), module("add", "pylv-class-add-fields.py")
    here = os.path.join(folder, name); os.makedirs(here, exist_ok=True); tmp = tempfile.mkdtemp(prefix="oracle_class_")
    try:
        with open(DONOR if fields else EMPTY, encoding="utf-8-sig") as f: text = f.read()
        old = pd.lv_decode(html.unescape(CTL.search(text).group(2))); n = struct.unpack_from(">I", old, 29)[0]
        was = os.path.join(tmp, "old", name + ".ctl"); os.makedirs(os.path.dirname(was))
        new = os.path.join(here, "~new"); os.makedirs(new, exist_ok=True)       # as deep as <name>.lvclass\\<name>.ctl: a field's class is linked relative to it
        with open(was, "wb") as f: f.write(old[33:33 + n])
        base = lvheap.extract(was, os.path.join(tmp, "old", "x"))
        with open(base, encoding="utf-8") as f: x = f.read()
        x = re.sub(r"\b(?:Pump|FastMotor)\.(lvclass|ctl)\b", lambda m: name + "." + m.group(1), x)
        with open(base, "w", encoding="utf-8") as f: f.write(x)
        if not fields:      # nothing to compose: LabVIEW's own empty control, renamed
            out = os.path.join(tmp, name + ".ctl"); lvheap.rebuild(base, out)
            with open(out, "rb") as f: ctl = f.read()
            return write(here, name, parent, fields, members, ctl, text, pd, more)
        cluster = "Cluster of class private data"; xml = os.path.join(new, name + ".xml"); vi = xml[:-4] + ".vi"
        with open(xml, "w", encoding="utf-8") as f:
            f.write('<VI _name="%s.vi" description="Private data."><Control _name="%s" type=%s uid="5001" uid_parent="root" value=%s outputs="value:"/></VI>%s' % (
                name, cluster, quoteattr("cluster{%s}" % ",".join("%s.%s" % ("ref{UDClassInst}" if is_obj(t) else t, f) for f, t, *_ in fields)), quoteattr("[%s]" % ",".join(l for *_, l in fields)),
                '\n<?lvmcp classes uid="5001" names="%s"?>' % "|".join(t[1] + ".lvclass" for _, t, *_ in fields if is_obj(t)) if any(is_obj(t) for _, t, *_ in fields) else ""))
        code, err = compose(xml, vi)
        if code: return code, "CLASS: " + err
        grown = lvheap.extract(vi, os.path.join(new, "x"))
        p = subprocess.run([sys.executable, "-B", os.path.join(SCRIPTS, "pylv-compose-ctl.py"), grown, name + ".ctl"], capture_output=True, text=True)
        if p.returncode: return p.returncode, "CLASS: " + p.stderr
        try: add.merge(base, grown, name + ".lvclass")
        except add.Refusal as r: return 2, "CLASS: %s" % r
        links(base, grown)
        out = os.path.join(tmp, name + ".ctl"); lvheap.rebuild(base, out)
        with open(out, "rb") as f: ctl = f.read()
    finally: shutil.rmtree(tmp, ignore_errors=True); shutil.rmtree(os.path.join(here, "~new"), ignore_errors=True)
    return write(here, name, parent, fields, members, ctl, text, pd, more)


def links(base, grown):
    """The classes of the object fields in the control's own link list (LIvi), which the merge keeps from the old control."""
    a, b = ET.parse(base), ET.parse(grown); to = a.getroot().find("LIvi/Section/*"); more = b.getroot().findall("LIfp/Section/*/FPPI")
    for x in more:          # LabVIEW's own (Pick up Item Msg.lvclass): the panel's record without its list of panel objects
        x.tag = "VIPI"; x.set("APILinkTailByte", "0"); x.remove(x.find("APILinkCacheList")); to.append(x)
    if more: a.write(base, encoding="utf-8", xml_declaration=True)


def listing(parents, members, props=()):
    items = ""
    if parents: items = '\t<Item Name="Parent Libraries" Type="Parent Libraries">\n%s\t</Item>\n' % "".join(
        '\t\t<Item Name="%s.lvclass" Type="Parent" URL="../../%s/%s.lvclass"/>\n' % (p, p, p) for p in parents)

    def vi(m, scope):       # as ClassMemberListing writes one; LabVIEW fills in the other properties on its next save
        if scope == 1: return '\t<Item Name="%s" Type="VI" URL="../%s"/>\n' % (m, m)
        return ('\t<Item Name="%s" Type="VI" URL="../%s">\n\t\t<Property Name="NI.ClassItem.MethodScope" Type="UInt">%d</Property>\n'
                '\t\t<Property Name="NI.LibItem.Scope" Type="Int">%d</Property>\n\t</Item>\n') % (m, m, scope, scope)
    scopes, inside = dict(members), {f for _, *fs in props for f in fs}
    for name, *fs in props:
        items += '\t<Item Name=%s Type="Property Definition">\n%s' % (quoteattr(name), "".join(
            '\t\t<Property Name="NI.ClassItem.Property.%s" Type="Str">%s</Property>\n' % (k, escape(name)) for k in ("LongName", "ShortName")))
        items += "".join(vi(f, scopes[f]) for f in fs) + "\t</Item>\n"
    return items + "".join(vi(m, s) for m, s in members if m not in inside)


def interface(folder, name, faces, members):
    here = os.path.join(folder, name); os.makedirs(here, exist_ok=True)
    text = "<?xml version='1.0' encoding='UTF-8'?>\n<LVClass LVVersion=\"26008000\">\n" + "".join(
        '\t<Property Name="%s" Type="%s">%s</Property>\n' % p for p in (
            ("NI.Lib.SourceVersion", "Int", 637566976), ("NI.Lib.Version", "Str", "1.0.0.0"), ("NI.LV.All.SourceOnly", "Bool", "true"),
            ("NI.LVClass.ClassNameVisibleInProbe", "Bool", "true"), ("NI.LVClass.IsInterface", "Bool", "true"),
            ("NI.LVClass.LowestCompatibleVersion", "Str", "1.0.0.0"))) + listing(faces, members) + "</LVClass>\n"
    with open(os.path.join(here, name + ".lvclass"), "w", encoding="utf-8-sig", newline="\r\n") as f: f.write(text)
    return 0, ""


def write(here, name, parent, fields, members, ctl, text, pd, more=((), ())):
    tail = pd.HEADER + struct.pack(">I", len(ctl)) + ctl + pd.TRAILER; version = "1.0.0.0"
    gen = history(ctl, name, parent, b"".join(flat(t, v) for _, t, v, _ in fields), version)
    text = CTL.sub(lambda m: m.group(1) + escape(pd.lv_encode(tail)) + m.group(3), text)
    text = GEN.sub(lambda m: m.group(1) + escape(pd.lv_encode(gen)) + m.group(3), text)
    text = re.sub(r'(NI\.Lib\.Version" Type="Str">)[^<]*', lambda m: m.group(1) + version, text)
    text = re.sub(r'(LowestCompatibleVersion" Type="Str">)[^<]*', lambda m: m.group(1) + version, text)
    items = '\t<Item Name="%s.ctl" Type="Class Private Data" URL="%s.ctl">\n\t\t<Property Name="NI.LibItem.Scope" Type="Int">2</Property>\n\t</Item>\n' % (name, name)
    lists = listing(([parent] if parent else []) + list(more[0]), [], ()), listing([], members, more[1])
    items = lists[0] + items + lists[1]
    text = text[:text.index("\t<Item Name=")] + items + "</LVClass>\n"
    with open(os.path.join(here, name + ".lvclass"), "w", encoding="utf-8-sig", newline="\r\n") as f: f.write(text)
    return 0, ""
