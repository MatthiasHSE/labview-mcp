"""The composer's own idea of every wire's type against the model's, with no LabVIEW and nothing
written: a wrong one is what a later node, tunnel or constant is then built on.

    <bundle>/python.exe nettypes.py <dir> [--part 0/4] [--scripts <aixml-pylabview dir>]
"""
import argparse, collections, glob, json, os, re, sys

NAMES = {"NumFloat64": "double", "NumFloat32": "single", "NumFloatExt": "extended", "NumComplex64": "complexsingle",
         "NumComplex128": "complexdouble", "NumComplexExt": "complexextended", "Boolean": "bool", "String": "string", "Path": "path",
         **{"Num%sInt%d" % (u, b): "%sint%d" % (u.lower(), b) for u in ("", "U") for b in (8, 16, 32, 64)}}


def shape(tree, fields):
    k = tree.get("Type")
    if k in ("Array", "SubArray"):
        n = len(tree.findall("Dimension"))
        return "array%s{%s}" % (".%d" % n if n > 1 else "", shape(fields(tree)[0], fields))
    if k == "Cluster": return "cluster{%s}" % ",".join(shape(f, fields) for f in fields(tree))
    if k == "Refnum" and tree.get("RefType") == "UDClassInst": return "ref{%s}" % (([i.get("Text") for i in tree.findall("Item")] or ["?"])[-1] or "?").replace(".lvclass", "")
    if k == "TypeDef": return shape(fields(tree)[0], fields)
    if k == "MeasureData": return {"TimeStamp": "timestamp", "Float64Waveform": "doublewaveform"}.get(tree.get("Flavor"), tree.get("Flavor"))
    items = [e.text for e in tree.findall("EnumLabel")]
    if items: return "%s{%s}" % (k[4:].lower(), ",".join(x.replace(",", "\\2C").replace(":", "\\3A") for x in items))
    return NAMES.get(k, k)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("dir"); ap.add_argument("--part", default="0/1"); ap.add_argument("--show", type=int, default=30)
    ap.add_argument("--scripts", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts", "aixml-pylabview"))
    a = ap.parse_args(); sys.path.insert(0, os.path.abspath(a.scripts))
    import aixml2vi as A
    k, n = map(int, a.part.split("/")); exp = json.load(open(os.path.join(a.dir, "expected.json")))
    seen, wrong, first, refused = 0, collections.Counter(), {}, collections.Counter()
    # a callee's wires are the program's (the net names are unique): c<height>_s<seed>_<n>.xml
    files = [(re.sub(r"^c\d+_|_\d+$", "", os.path.basename(f)[:-4]), f) for g in ("s*.xml", "c?_s*.xml") for f in glob.glob(os.path.join(a.dir, g))]
    # a class member's too: m<height>_K<seed><letter>~<method>.xml
    files += [("s" + re.search(r"_K(\d+)", f).group(1), f) for f in glob.glob(os.path.join(a.dir, "m*_K*~*.xml"))]
    for name, file in sorted(files)[k::n]:
        c = A.Composer(A.OWN_PARTS); c.search_dirs = [a.dir]; c.caller_file = file[:-4] + ".vi"
        if "~" in file: d, f = os.path.split(file); c.caller_file = os.path.join(d, *f[:-4].split("_", 1)[1].split("~")) + ".vi"; c.search_dirs = [os.path.dirname(c.caller_file)]
        try: c.compose(file)
        except A.Unsupported as e: refused[re.sub(r"\d+", "#", str(e))[:110]] += 1
        for net, want in exp[name]["types"].items():
            got = c.net_type.get(net)
            if got is None: continue
            seen += 1; want = re.sub(r"(int\d+\{[^}]*\})|\.[A-Za-z]\w*(?=[,}])", lambda m: m.group(1) or "", want); got = shape(got, A.fields)
            if got != want:
                key = "%-28s %s, not %s" % (exp[name]["makers"].get(net, "tunnel, constant or control"), got, want)
                wrong[key] += 1; first.setdefault(key, "%s net %s" % (name, net))
    print("%d wires, %d mistyped; %d programs refused" % (seen, sum(wrong.values()), sum(refused.values())))
    for key, m in wrong.most_common(a.show): print("%4d  %s   (%s)" % (m, key, first[key]))
    for key, m in refused.most_common(8): print("%4d  refused: %s" % (m, key))


if __name__ == "__main__":
    main()
