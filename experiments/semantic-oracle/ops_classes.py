"""LabVIEW classes: a random hierarchy per program (a parent, one or two children, sometimes a grandchild),
dynamic methods with overrides that may call the parent, static methods, objects of mixed run-time class on a
parent's wire. A member is a program of its own, `m<height>_<Class>~<Method>.xml`; classes.json tells
compose.py which .lvclass files to write (make_class.py) before any member.

A net of type ("obj", class) carries an Obj: its run-time class and the private data of every level. The panel
shows no object: each object the top diagram makes is probed with the methods that read it."""
import generate
from generate import *
from xml.sax.saxutils import quoteattr

ERR = "cluster{bool.status,int32.code,string.source}"
PANE = {"in": 11, "err": 8, "out": 3, "eout": 0, "ins": [10, 9], "outs": [2, 1, 4]}      # pattern 4815, a class member's
FIELDS = ["Speed", "Name", "Count", "Gain (dB)", "On", "n", "last value"]
FTYPES = ["double", "double", "int32", "int32", "string", "string", "bool", "uint8", "int16", "single", "uint64"]
MINE = {"Object", "Method", "To More Specific Class", "Object Array", "Dispatch Loop", "Object Equal?", "Object Select", "Object Case"}
CLASSES = {}                                    # name -> Cls, every program's (names are unique per seed)


class Obj:
    def __init__(self, cls, data): self.cls, self.data = cls, data
    def __eq__(self, o): return isinstance(o, Obj) and (self.cls, self.data) == (o.cls, o.data)
    def set(self, cls, new): return Obj(self.cls, {**self.data, cls: {**self.data[cls], **new}})


class Cls:
    def __init__(self, name, parent, fields): self.name, self.parent, self.fields, self.methods = name, parent, fields, {}
    def chain(self): return [self] + (self.parent.chain() if self.parent else [])
    def find(self, m): return next((c.methods[m] for c in self.chain() if m in c.methods), None)
    def fresh(self): return Obj(self.name, {c.name: {n: v for n, _, v in c.fields} for c in self.chain()})


is_obj = lambda t: isinstance(t, tuple) and t[0] == "obj"
cls = lambda t: CLASSES[t[1]]
under = lambda a, b: is_obj(a) and is_obj(b) and any(c.name == b[1] for c in cls(a).chain())     # may a feed b?


def has_obj(t): return is_obj(t) or isinstance(t, tuple) and any(has_obj(x) for x in t[1:])


def common(a, b): return ("obj", next(c.name for c in cls(a).chain() if under(b, ("obj", c.name))))


# --- the base functions learn the new type
_default, _spell, _lit = generate.default, generate.spell, generate.lit
_value, _const, _net = generate.Program.value, generate.Diagram.const, generate.Diagram.net
generate.default = lambda t: cls(t).fresh() if is_obj(t) else _default(t)
generate.spell = lambda t: "ref{UDClassInst}" if is_obj(t) else _spell(t)
generate.lit = lambda t, v: "" if is_obj(t) else _lit(t, v)
default, spell, lit = generate.default, generate.spell, generate.lit


def value(self, t):
    if is_obj(t): return cls(t).fresh()
    if has_obj(t): raise Skip()                 # no literal holds an object
    return _value(self, t)


def const(self, t, v=None, control=False):
    if has_obj(t) and not is_obj(t): raise Skip()
    return _const(self, t, v, control and not is_obj(t))


def net(self, t):
    n = _net(self, t)
    if has_obj(t): self.p.types[n] = typed(t)
    return n


def typed(t):
    """spell() with the class named, for nettypes.py; AIXML's type string names none."""
    if is_obj(t): return "ref{%s}" % t[1]
    if is_arr(t): return "array{%s}" % typed(t[1])
    if is_clu(t): return "cluster{%s}" % ",".join("%s.%s" % (typed(x), n) for n, x in t[1])
    return spell(t)


generate.Program.value, generate.Diagram.const, generate.Diagram.net = value, const, net
named_class = lambda n: ' class="@DIR@\\5C%s\\5C%s.lvclass"' % (n, n)


def setup(p, d):
    was = p.decor
    p.decor = lambda t, v: named_class(t[1]) if is_obj(t) else was(t, v)
    p.classes = []
    if not MINE & set(p.names): return
    r = p.r; names = "ABCD"[:r.choice([2, 2, 3, 3, 4])]; stem = "K%d" % p.seed
    for k, x in enumerate(names):
        parent = None if not k else p.classes[0] if k < 3 or r.random() < .3 else p.classes[r.randint(1, k - 1)]
        fs = []
        for f in r.sample(FIELDS, r.randint(1, 3) if not k else r.randint(0, 2)):
            t = r.choice(FTYPES); fs.append((f, t, default(t) if r.random() < .4 else p.value(t)))
        c = Cls(stem + x, parent, fs); CLASSES[c.name] = c; p.classes.append(c)
    root = p.classes[0]; p.level, p.heights = getattr(p, "level", 0), getattr(p, "heights", [0])
    top, p.level = p.level, 1      # a member is a callee: the operations on the program's own panel stay out
    for c in p.classes: getter(p, c)
    who(p)
    for m in range(r.randint(1, 3)): dynamic(p, "Do %d" % m)
    for c in p.classes:
        if r.random() < .5 and c.fields: member(p, c, "Stat %s.vi" % c.name[-1], False, pane(p))   # a static name an ancestor has too is an error
    p.level = top
    for c in p.classes + r.sample(p.classes, 1): d.const(("obj", c.name))
    text = {"classes": [{"name": c.name, "parent": c.parent.name if c.parent else None,
                         "fields": [[n, t, v, lit(t, v)] for n, t, v in c.fields], "members": sorted(c.methods)} for c in p.classes]}
    p.files["k_s%d.json" % p.seed] = json.dumps(text)


generate.SETUP.append(setup)


class Member:
    pass


def pane(p):
    r = p.r; t = ["double", "int32", "string", "bool"]
    return ([(n, r.choice(t)) for n in r.sample(["x", "amount", "text in"], r.randint(0, 2))],
            [(n, r.choice(t)) for n in r.sample(["y", "result", "was"], r.randint(1, 2))])


def begin(p, c, name, dyn, sig, need):
    """The member's diagram with its object, inputs and error on their terminals."""
    m = Member(); m.cls, m.name, m.dyn, m.sig, m.height = c, name, dyn, sig, 0
    m.lin, m.lout = c.name + " in", c.name + " out"
    b = m.body = Diagram(p, "root", 1); o = ("obj", c.name)
    m.obj = b.net(o); m.need = need; m.ins = []
    b.xml.append('<Control _name="%s" type="ref{UDClassInst}"%s value="" uid="%d" uid_parent="root" outputs="value:%s" conIdx="%d" connection="%s"/>' % (
        m.lin, named_class(c.name), p.new(), m.obj, PANE["in"], "dynamic" if dyn else "required"))
    for (n, t), at, q in zip(sig[0], PANE["ins"], need):
        v = p.value(t); net = b.net(t); m.ins.append((n, t, v, q, net))
        b.xml.append('<Control _name="%s" type="%s" value=%s uid="%d" uid_parent="root" outputs="value:%s" conIdx="%d" connection="%s"/>' % (
            n, t, quoteattr(lit(t, v)), p.new(), net, at, "required" if q else "recommended"))
    m.err = "%d.v" % p.new()
    b.xml.append('<Control _name="error in" type="%s" value="[false,0,]" uid="%d" uid_parent="root" outputs="value:%s" conIdx="%d" connection="recommended"/>' % (ERR, p.new(), m.err, PANE["err"]))
    return m


def end(p, m, o, outs, err):
    b = m.body; m.out = o; m.outs = []
    b.xml.append('<Indicator _name="%s" type="ref{UDClassInst}"%s value="" uid="%d" uid_parent="root" inputs="value:%s" conIdx="%d" connection="%s"/>' % (
        m.lout, named_class(m.cls.name), p.new(), o, PANE["out"], "dynamic" if m.dyn else "recommended"))
    for (n, t), at, q in zip(m.sig[1], PANE["outs"], outs):
        m.outs.append((n, t, q))
        b.xml.append('<Indicator _name="%s" type="%s" value=%s uid="%d" uid_parent="root" inputs="value:%s" conIdx="%d" connection="recommended"/>' % (
            n, t, quoteattr(lit(t, default(t))), p.new(), q, at))
    b.xml.append('<Indicator _name="error out" type="%s" value="[false,0,]" uid="%d" uid_parent="root" inputs="value:%s" conIdx="%d" connection="recommended"/>' % (ERR, p.new(), err, PANE["eout"]))
    m.cls.methods[m.name] = m
    p.files["m%d_%s~%s" % (m.height, m.cls.name, m.name[:-3])] = '<?xml version="1.0" encoding="UTF-8"?>\n<VI _name="%s.lvclass\\3A%s" description="A member.">\n%s\n</VI>\n' % (
        m.cls.name, m.name, "\n".join(b.xml))
    return m


def unbundle(b, o, c, names=None):
    fs = [f for f in c.fields if names is None or f[0] in names]
    return b.node("Unbundle By Name", [("input cluster", o)], [(n, t) for n, t, _ in fs],
                  lambda v: tuple(v.data[c.name][n] for n, *_ in fs), ' fields="%s"' % ",".join(esc(n) for n, *_ in fs))


def bundle(b, o, c, new):
    """new {field: net}: Bundle By Name on the class wire."""
    ns = list(new); return b.node("Bundle By Name", [(n, new[n]) for n in ns] + [("input cluster", o)], [("output cluster", ("obj", c.name))],
                                  lambda *v: (v[-1].set(c.name, dict(zip(ns, v))),), ' fields="%s"' % ",".join(map(esc, ns)))[0]


def getter(p, c):
    """Static `Get.vi`: every field of this level."""
    if not c.fields: return
    m = begin(p, c, "Get %s.vi" % c.name[-1], False, ([], [(n + " out", t) for n, t, _ in c.fields]), [])
    end(p, m, m.obj, unbundle(m.body, m.obj, c), m.err)


def who(p):
    """Dynamic `Who.vi`, overridden by every class: the run-time class as a number."""
    for k, c in enumerate(p.classes):
        m = begin(p, c, "Who.vi", True, ([], [("id", "int32")]), []); end(p, m, m.obj, [m.body.const("int32", 100 + k)[0]], m.err)


def dynamic(p, name):
    r = p.r; sig = pane(p); need = [r.random() < .5 for _ in sig[0]]
    for c in p.classes:
        if c.parent is None or r.random() < .6: member(p, c, name + ".vi", True, sig, need)


def member(p, c, name, dyn, sig, need=None):
    """A method with a random body: reads fields, computes, writes fields; an override may call its parent."""
    r = p.r; need = need if need is not None else [r.random() < .5 for _ in sig[0]]; m = begin(p, c, name, dyn, sig, need); b = m.body; o, err = m.obj, m.err
    b.nets.remove((m.obj, ("obj", c.name)))     # the object wire is this function's
    par = c.parent.find(name) if dyn and c.parent else None; when = r.choice(["first", "last", ""]) if par else ""

    def up(o, err):
        args = []
        for n, t, v, q, _ in par.ins: args.append(b.pick(lambda y: y == t)[0] if q or r.random() < .7 else None)
        on = [b.net(t) for _, t in sig[1]]; u, out, e2 = p.new(), "%d.v" % p.new(), "%d.v" % p.new(); p.used.append("Call Parent Class Method")
        for x in on: p.maker[x] = "Call Parent Class Method"
        # the terminals carry the names of THIS member's pane
        ins = [("%s in" % c.name, o)] + [(n, a) for (n, *_), a in zip(par.ins, args) if a] + [("error in", err)]
        b.xml.append('<Node _name="Call Parent Class Method" inputs=%s outputs=%s uid="%d" uid_parent="root"/>' % (
            quoteattr(",".join("%s:%s" % x for x in ins)),
            quoteattr(",".join("%s:%s" % x for x in [("%s out" % c.name, out)] + [(n, x) for (n, _), x in zip(sig[1], on)] + [("error out", e2)])), u))

        def run(e):
            res = invoke(par, e[o], [e[a] if a else None for a in args])
            e[out] = res[0]; e.update(zip(on, res[1:]))
        b.ops.append(run); m.height = max(m.height, par.height + 1)
        return out, e2
    for t in sorted({"int32", "double", "string", "bool"} | {t for _, t in sig[0]}): b.const(t)
    if when == "first": o, err = up(o, err)
    if c.fields: unbundle(b, o, c, r.sample([f[0] for f in c.fields], r.randint(1, len(c.fields))))
    was, p.pool = (p.pool, p.flat), None; p.flat = [k for k in p.flat if k in OPS and k not in MINE and not k.startswith("SubVI")] or ["Add"]; p.pool = p.flat + [k for k in was[0] if k in STRUCT]
    fill(b, r.randint(1, 4)); p.pool, p.flat = was
    if c.fields and r.random() < .85:
        new = {}
        for n, t, _ in r.sample(c.fields, r.randint(1, len(c.fields))):
            try: new[n] = b.pick(lambda y: y == t)[0]
            except Skip: new[n] = b.const(t)[0]
        o = bundle(b, o, c, new); b.nets.pop()
    if when == "last": o, err = up(o, err)
    end(p, m, o, [b.pick(lambda y: y == t)[0] for _, t in sig[1]], err)


def invoke(m, o, args):
    """What the call answers: the object, then the outputs. An unwired input takes the DISPATCHED member's own default."""
    w = {m.obj: o}
    for (_, _, v, _, q), a in zip(m.ins, args): w[q] = v if a is None else a
    m.body.run(w)
    return [w[m.out]] + [w[q] for *_, q in m.outs]


def call(d, o, t, name, all_out=False):
    """Call a method on object net o of class t; answers the nets of the object and the outputs."""
    p, r = d.p, d.p.r; m = cls(t).find(name); args = []
    for n, y, v, q, _ in m.ins: args.append(d.pick(lambda z: z == y)[0] if q or r.random() < .7 else None)
    ins = [(m.lin, o)] + [(n, a) for (n, *_), a in zip(m.ins, args) if a]; r.shuffle(ins)
    # the object output keeps the wire's class, a static call's too (_adapt_class_terminals: NI's 2D Feather facade)
    out = d.net(t); on = [d.net(y) for _, y, _ in m.outs]
    for x in [out] + on: p.maker[x] = ("dynamic" if m.dyn else "static") + " method"
    outs = [(m.lout, out)] + [(esc(n), x) for (n, *_), x in zip(m.outs, on)]
    d.xml.append('<Call target="%s.lvclass\\3A%s" inputs=%s outputs=%s uid="%d" uid_parent="%s"/>' % (
        m.cls.name, name, quoteattr(",".join("%s:%s" % x for x in ins)), quoteattr(",".join("%s:%s" % x for x in outs)), p.new(), d.uid))
    p.heights[-1] = max(p.heights[-1], 1 + max(c.methods[name].height for c in p.classes if name in c.methods)); p.used.append("Method")

    def run(e):
        i = CLASSES[e[o].cls].find(name) if m.dyn else m; res = invoke(i, e[o], [e[a] if a else None for a in args])
        e[out] = res[0]; e.update(zip(on, res[1:]))
    d.ops.append(run)
    return [out] + on


@op("Method")
def method(d, name):
    o, t = d.pick(is_obj); ms = sorted({m for c in cls(t).chain() for m in c.methods if m != "Who.vi"} | {"Who.vi"})
    call(d, o, t, d.p.r.choice(ms))


@op("Object")
def an_object(d, name):
    if not d.p.classes: raise Skip()
    d.const(("obj", d.p.r.choice(d.p.classes).name))


@op("To More Specific Class")
def specific(d, name):
    o, t = d.pick(is_obj); low = [c for c in d.p.classes if under(("obj", c.name), t)]; g = d.p.r.choice(low); gt = ("obj", g.name); tc = d.const(gt)[0]
    fits = lambda v: under(("obj", v.cls), gt)
    q, err = raw(d, name, [("reference", o), ("target class", tc)], [("specific class reference", gt, "show"), ("error out", None, "wire")],
                 lambda v, _: (v, 0) if fits(v) else (g.fresh(), 1448))
    d.node("Unbundle By Name", [("input cluster", err)], [("code", "int32")], lambda v: (v,), ' fields="code"')


@op("Object Array")
def object_array(d, name):
    n = [d.pick(is_obj) for _ in range(d.p.r.randint(1, 4))]; t = n[0][1]
    for _, y in n: t = common(t, y)
    d.node("Build Array", [("element", x) for x, _ in n], [("appended array", arr(t))], lambda *v: (list(v),))


@op("Dispatch Loop")
def dispatch_loop(d, name):
    """An array of objects through a loop, one dynamic call per element; its outputs and objects indexed out."""
    a, t = d.pick(lambda y: is_arr(y) and is_obj(y[1])); r, p = d.p.r, d.p; u = p.new(); b = Diagram(p, str(u), 2); i = "%d.v" % p.new()
    el = tun(b, a, 1, "index"); ms = sorted({m for c in cls(t[1]).chain() for m in c.methods if c.methods[m].dyn}); res = []
    for y in ["double", "int32", "string", "bool"]: b.const(y)
    for k, m in enumerate(r.sample(ms, min(len(ms), r.randint(1, 2)))): got = call(b, el, t[1], m); res += got; el = got[0]
    outs = []
    for q, y in b.nets:
        if q not in res: continue
        o = d.net(arr(y)); p.maker[o] = "dispatch in a loop"; outs.append((q, o))
        b.xml.append('<Tunnel _id="Out%d" mode="index" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (len(outs), q, o, p.new(), u))
    d.xml.append('<Structure _name="For Loop" count="%s" maxin="" maxout="" uid="%d" uid_parent="%s">%s</Structure>' % (i, u, d.uid, "\n".join(b.xml)))
    first = b.xml[0].split('outputs="value:')[1].split('"')[0]

    def run(e):
        got = [[] for _ in outs]
        for v in e[a]:
            w = {first: v}; b.run(w)
            for g, (q, _) in zip(got, outs): g.append(w[q])
        for g, (_, o) in zip(got, outs): e[o] = g
    d.ops.append(run)


@op("Object Equal?")
def object_equal(d, name):
    """Two objects are equal when their run-time class and all their data are."""
    a, t = d.pick(is_obj); two = [x for x, y in d.nets if y == t and x != a]     # a wire against itself tells nothing
    if not two: two = [d.const(t)[0]]
    b = d.p.r.choice(two); n = d.p.r.choice(["Equal?", "Not Equal?"]); o = CMP[n][0]
    d.node(n, [("x", a), ("y", b)], [(o, "bool")], lambda x, y: ((x == y) == (n == "Equal?"),))


@op("Object Select")
def object_select(d, name):
    a, t = d.pick(is_obj); s = d.pick(lambda y: y == "bool")[0]; b, u = d.pick(is_obj)
    d.node("Select", [("t", a), ("s", s), ("f", b)], [("s? t:f", common(t, u))], lambda x, c, y: (x if c else y,))


@op("Object Case")
def object_case(d, name):
    """A frame per value, each handing out an object of another class: the tunnel is their nearest ancestor."""
    r, p = d.p.r, d.p; s = d.pick(lambda y: y == "bool")[0]; u = p.new(); xml, got = [], []
    for lab in ("True", "False"):
        f = p.new(); b = Diagram(p, str(f), d.depth + 1); o, t = b.const(("obj", r.choice(p.classes).name))
        for y in ["double", "int32", "string", "bool"]: b.const(y)
        if r.random() < .6: o = call(b, o, t, r.choice(sorted(m for c in cls(t).chain() for m in c.methods)))[0]; t = dict(b.nets)[o]
        b.xml.append('<Tunnel _id="Out1" inputs="value:%s" uid="%d" uid_parent="%d"/>' % (o, p.new(), f)); got.append((b, o, t))
        xml.append('<CaseFrame selector="%s" selectout="" uid="%d" uid_parent="%d">%s</CaseFrame>' % (lab, f, u, "\n".join(b.xml)))
    on = d.net(common(got[0][2], got[1][2])); p.maker[on] = name; p.used.append(name)
    xml.append('<Tunnel _id="Out1" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (on, p.new(), u))
    d.xml.append('<Structure _name="Case Structure" selectin="%s" uid="%d" uid_parent="%s">%s</Structure>' % (s, u, d.uid, "\n".join(xml)))

    def run(e):
        b, o, _ = got[0 if e[s] else 1]; w = {}; b.run(w); e[on] = w[o]
    d.ops.append(run)


def probe(p, d):
    """Every object of the top diagram read out: its class by dispatch, its data level by level."""
    if not getattr(p, "classes", None): return
    p.flat, p.pool = ["Add"], ["Add"]
    for n, t in list(d.nets):
        if is_arr(t) and is_obj(t[1]):
            n = d.node("Index Array", [("array", n), ("index", d.const("int32", p.r.randint(0, 2))[0])], [("element", t[1])],
                       lambda x, i, z=t[1]: (x[i] if i < len(x) else default(z),))[0]; t = t[1]
        if not is_obj(t) or p.maker.get(n, "").endswith("method") and p.r.random() < .3: continue
        call(d, n, t, "Who.vi")
        for c in cls(t).chain():
            if c.fields: call(d, n, t, "Get %s.vi" % c.name[-1])


generate.FINISH.append(probe)
