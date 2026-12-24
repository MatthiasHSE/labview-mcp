"""Which type LabVIEW coerces two unlike numeric inputs to, MEASURED: x+y with both 0, then the
result's fingerprint - its decrement (signedness) and repeated squares of 2 (width, float).

    python coercion.py <dir>              writes the probes; then compose.py <dir>, run.ps1 -Dir <dir>
    python coercion.py <dir> --report     the table
"""
import json, os, sys

T = ["int8", "uint8", "int16", "uint16", "int32", "uint32", "int64", "uint64", "single", "double"]


def mark(t):
    if t in ("single", "double"): f = lambda v: float(v)
    else:
        b = int(t.lstrip("uint")); s = t[0] != "u"
        def f(v):
            v = int(v) % 2 ** b
            return v - 2 ** b if s and v >= 2 ** (b - 1) else v
    out, v = [float(f(-1))], 2
    for _ in range(7):
        v = f(v * v); out.append(float(v))
    if t == "single": out[-1] = float("inf")
    return ["inf" if x == float("inf") else x for x in out]


def main():
    d = sys.argv[1]; os.makedirs(d, exist_ok=True)
    if "--report" in sys.argv:
        act = json.load(open(os.path.join(d, "actual.json"))); marks = {json.dumps(mark(t)): t for t in T}
        for op in ("Add", "Divide"):
            print("%-7s" % op + " ".join("%7s" % t for t in T))
            for a in T:
                print("%-7s" % a + " ".join("%7s" % marks.get(json.dumps([float(x) if x != "inf" else x for x in act["s%s_%s_%s" % (op, a, b)].get("outputs", {}).get("o", [])]), "?" + act["s%s_%s_%s" % (op, a, b)]["state"]) for b in T))
        return
    exp = {}
    for op, out in (("Add", "x+y"), ("Divide", "x/y")):
        for a in T:
            for b in T:
                n, u, x = "s%s_%s_%s" % (op, a, b), 4300, []
                def node(name, ins, o):
                    nonlocal u; u += 1
                    x.append('<Node _name="%s" inputs="%s" outputs="%s:%d.v" uid="%d" uid_parent="root"/>' % (name, ins, o, u, u)); return "%d.v" % u
                x.append('<Control _name="x" type="%s" value="0" outputs="value:4200.v" uid="4200" uid_parent="root"/>' % a)
                x.append('<Control _name="y" type="%s" value="%d" outputs="value:4201.v" uid="4201" uid_parent="root"/>' % (b, op == "Divide"))
                s = node(op, "x:4200.v,y:4201.v", out); taps = [node("Decrement", "x:%s" % s, "x-1")]
                v = node("Increment", "x:%s" % node("Increment", "x:%s" % s, "x+1"), "x+1")
                for _ in range(7): v = node("Square", "x:%s" % v, "x^2"); taps.append(v)
                taps = [node("To Double Precision Float", "number:%s" % t, "double precision float") for t in taps]
                r = node("Build Array", ",".join("element:%s" % t for t in taps), "appended array")
                x.append('<Indicator _name="o" type="array{double}" value="[]" inputs="value:%s" uid="4900" uid_parent="root"/>' % r)
                open(os.path.join(d, n + ".xml"), "w").write('<VI _name="%s.vi" description="Coercion probe.">\n%s\n</VI>\n' % (n, "\n".join(x)))
                exp[n] = {"outputs": {"o": {}}}
    json.dump(exp, open(os.path.join(d, "expected.json"), "w"))


if __name__ == "__main__":
    main()
