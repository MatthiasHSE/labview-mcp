"""The VI's own panel: local variables, control references, property and invoke nodes, Value Change
events with a trace, and the classic loops (state machine, producer/consumer, stopped second loop).
Every session is ordered by its error wire, so every value is determined."""
import generate
from generate import *
from xml.sax.saxutils import quoteattr


def op(*names):
    """These work on the program's own panel, so they stay out of a callee."""
    def deco(f):
        def top_level_only(d, name):
            if getattr(d.p, "level", 0): raise Skip()
            return f(d, name)
        generate.op(*names)(top_level_only)
        return f
    return deco


ACTS = ["prop", "local", "reinit", "terminal", "generic"]
generate.PARTS += ACTS
NOERR = "error in (no error)"
SGNL = "Value (Signaling)"
ERR = ("error out", None, "wire")
enum = lambda *l: ("enum", l)
is_enum = lambda t: isinstance(t, tuple) and t[0] == "enum"
DISABLED = enum("Enabled", "Disabled", "Disabled and Grayed Out")
WORDS = ["Idle", "Init", "Run", "Fault", "Exit", "Load", "Cool"]


no_obj = lambda t: "'obj'" not in repr(t)     # an object's control has no reference to compose, and a constant holding one names its class in a trailer only


def cls(t, ring=False):
    if ring: return "LV.Ring"
    if is_enum(t): return "LV.Enum"
    if is_arr(t) or is_a2(t): return "LV.Array"
    if is_clu(t): return "LV.Cluster"
    return {"bool": "LV.Boolean", "string": "LV.String"}.get(t, "LV.Digital")


class Ctl:
    """A panel object of this session's own: its state in the model."""
    def __init__(self, p, t, name=None, ring=None, xml=None, uid="root", attrs="", ind=None, value=None):
        r = p.r; self.t, self.ring, self.p = t, ring, p; u = p.new(); self.name = name or "%s%d" % (r.choice(["c", "In ", "x_"]), u)
        self.val = self.dflt = value if value is not None else r.randrange(len(t[-1])) if is_enum(t) else r.randrange(len(ring)) if ring else p.value(t)
        self.vis, self.dis, self.items = True, 0, list(ring or (t[-1] if is_enum(t) else []))
        self.ind = r.random() < .3 if ind is None else ind; self.uid = u; self.term = "%d.v" % u; self.desc = r.choice(["", "", "what it is"])
        if spell(t) == "cluster{bool.status,int32.code,string.source}": self.desc = "what it is"   # without one it keeps the palette's own text (s199114)
        if ring: attrs += ' style="Ring" items="%s"' % ",".join(ring)
        if t[0] == "obj": attrs += p.decor(t, self.val)     # its class
        if self.desc: attrs += ' description="%s"' % self.desc
        self.rest = 'type=%s uid="%d"' % (quoteattr(spell(t)), u), 'value=%s%s' % (quoteattr(lit(t, self.val)), attrs)
        if xml is not None: self.place(xml, uid)

    def place(self, xml, uid, net=""):
        xml.append('<%s _name="%s" %s uid_parent="%s" %s %sputs="value:%s"/>' % ("Indicator" if self.ind else "Control", self.name, self.rest[0], uid, self.rest[1], "in" if self.ind else "out", net))


def etype(r): return enum(*r.sample(WORDS, r.randint(2, 5)))


def shown(d, n, t):
    """An enum net made readable by the other operations."""
    if is_enum(t): raw(d, "To Long Integer", [("number", n)], [("32bit integer", "int32", "show")], lambda v: (v,))


def feed(d, t):
    """A net that may be written to a control of type t, and the coercion."""
    if is_enum(t):
        n, u = "%d.v" % d.p.new(), d.p.new(); v = d.p.r.randrange(len(t[-1]))
        d.xml.append('<Constant _name="k%d" type=%s uid="%d" uid_parent="%s" value="%d" outputs="value:%s"/>' % (u, quoteattr(spell(t)), u, d.uid, v, n))
        d.ops.append(lambda e: e.__setitem__(n, v)); return n, lambda x: x
    try: n, y = d.pick(lambda q: q == t or (t in NUM and q in NUM))
    except Skip: n, y = d.const(t)
    return n, (lambda x: x) if y == t else (lambda x: conv(t, x))


def static_ref(d, c):
    u = d.p.new(); n = "%d.v" % u; d.p.used.append("VI Server Reference")
    d.xml.append('<Node _name="VI Server Reference" element="%s" outputs="%s:%s" uid="%d" uid_parent="%s"/>' % (c.name, c.name, n, u, d.uid))
    d.ops.append(lambda e: e.__setitem__(n, c)); return n


READ = {"Visible": ("bool", lambda c: c.vis), "Label.Text": ("string", lambda c: c.name), "Indicator": ("bool", lambda c: c.ind),
        "Description": ("string", lambda c: c.desc)}


def prop(d, c, err, ref=None, only=None):
    """One Property Node on c: reads and writes from top to bottom. Returns the error net."""
    r = d.p.r; k = cls(c.t, c.ring); fields, ins, outs, acts = [], [], [], []
    names = {("read", x) for x in ("Value", "Value", "Visible", "Disabled", "Label.Text", "Indicator", "Description")} | {("write", x) for x in ("Value", SGNL, "Visible", "Disabled")}
    if c.items: names |= {("read", "Strings []"), ("read", "Number of Items")} | ({("write", "Strings []")} if c.ring else set())
    if is_arr(c.t): names.add(("read", "Number Of Dimensions"))
    todo = only or r.sample(sorted(names), r.randint(1, 4))
    for mode, f in todo:
        fields.append("%s+%s" % (mode, f))
        if mode == "read":
            if f == "Value": t, g = c.t, lambda c: c.val
            elif f == "Disabled": t, g = DISABLED, lambda c: c.dis          # an enum wire, not the uint8 it looks like
            elif f == "Strings []": t, g = arr("string"), lambda c: list(c.items)
            elif f == "Number of Items": t, g = "uint32", lambda c: len(c.items)
            elif f == "Number Of Dimensions": t, g = "uint32", lambda c: 1
            else: t, g = READ[f]
            outs.append((f, t, "wire" if is_enum(t) else "show")); acts.append(("r", g))
        else:
            if f in ("Value", SGNL):
                n, co = feed(d, c.t); g = lambda c, v, co=co: setattr(c, "val", co(v))
            elif f == "Visible": n = d.pick(lambda q: q == "bool")[0]; g = lambda c, v: setattr(c, "vis", v)
            elif f == "Disabled": n = d.const("uint8", r.randint(0, 2))[0]; g = lambda c, v: setattr(c, "dis", v)
            else:
                n = d.const(arr("string"), r.sample(WORDS, len(c.items)))[0]; g = lambda c, v: setattr(c, "items", list(v))
            ins.append((f, n)); acts.append(("w", g))
    link = ' link="%s"' % c.name if ref is None else ""

    def fn(*a):
        a = list(a); c_ = a.pop(0) if ref is not None else c; a.pop(0); res = []
        for m, g in acts:
            if m == "r": res.append(g(c_))
            else: g(c_, a.pop(0))
        return ([c_] if ref is not None else []) + [0] + res
    on = node(d, "Property Node", ' fields="%s" type="{%s}"%s' % (",".join(fields), k, link),
              ([("reference", ref)] if ref is not None else []) + [(NOERR, err)] + ins, ([("reference out", None, "wire")] if ref is not None else []) + [ERR] + outs, fn)
    for (_, t, _), n in zip(outs, on[-len(outs):] if outs else []): shown(d, n, t)
    return on[0 if ref is None else 1]


def node(d, name, attrs, ins, outs, fn):
    """raw() with attributes on the node."""
    k = len(d.xml); on = raw(d, name, ins, outs, fn); d.xml[k] = d.xml[k].replace("<Node ", "<Node%s " % attrs, 1)
    for n, (_, _, use) in zip(on, outs):
        if use == "show": d.p.maker[n] = "%s %s" % (name, attrs.strip()[:90])
    return on


def in_sequence(d, err, body):
    """body(b) on the diagram of a one-frame sequence the error wire runs through: what has no error terminal is ordered too."""
    u = d.p.new(); b = Diagram(d.p, str(u), d.depth + 1); b.nets = []
    ins = [tun(b, err, 1)]; got = []

    def bring(n):
        got.append((n, tun(b, n, len(got) + 2))); return got[-1][1]
    outs = body(b, bring); e2 = "%d.v" % d.p.new(); on = []
    b.xml.append('<Tunnel _id="Out1" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (ins[0], e2, d.p.new(), u))
    for k, (n, t, nm) in enumerate(outs):
        o = "%d.v" % d.p.new() if is_enum(t) else d.net(t); d.p.maker[o] = nm; on.append((n, o))
        b.xml.append('<Tunnel _id="Out%d" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 2, n, o, d.p.new(), u))
    d.xml.append('<Structure _name="Flat Sequence Frame" uid="%d" uid_parent="%s">%s</Structure>' % (u, d.uid, "\n".join(b.xml)))

    def run(e):
        q = {i: e[n] for n, i in got}; q[ins[0]] = 0; b.run(q); e[e2] = 0
        for n, o in on: e[o] = q[n]
    d.ops.append(run)
    for (n, t, _), (_, o) in zip(outs, on): shown(d, o, t)
    return e2


def local(d, c, err, write):
    d.p.used.append("Local Variable")
    if write: n, co = feed(d, c.t)

    def body(b, bring):
        u = d.p.new(); q = bring(n) if write else "%d.v" % d.p.new()
        b.xml.append('<Node _name="Local Variable" element="%s" %s="%s:%s" uid="%d" uid_parent="%s"/>' % (c.name, "inputs" if write else "outputs", c.name, q, u, b.uid))
        b.ops.append((lambda e: setattr(c, "val", co(e[q]))) if write else (lambda e: e.__setitem__(q, c.val)))
        return [] if write else [(q, c.t, "Local Variable read")]
    return in_sequence(d, err, body)


def reinit(d, c, err, ref):
    f = lambda *_: (setattr(c, "val", c.dflt), 0)[1:]
    I = [("reference", ref)] if ref else []
    return node(d, "Invoke Node", ' target="Reinit To Dflt" type="{%s}"%s' % (cls(c.t, c.ring), "" if ref else ' link="%s"' % c.name), I + [(NOERR, err)], [ERR], f)[0]


def code(d, err):
    """The session's error code, shown: 0, or the model or the composer is wrong."""
    n = node(d, "Unbundle By Name", ' fields="code"', [("input cluster", err)], [("code", "int32", "show")], lambda e: (e,))[0]
    d.p.maker[n] = "session error code"


def noerr(d):
    n, u = "%d.v" % d.p.new(), d.p.new()
    d.xml.append('<Constant _name="e%d" type="cluster{bool.status,int32.code,string.source}" uid="%d" uid_parent="%s" value="[false,0,]" outputs="value:%s"/>' % (u, u, d.uid, n))
    d.ops.append(lambda e: e.__setitem__(n, 0)); return n


def ctype(d, wide=True):
    r = d.p.r; k = r.random()
    if k < .15: return etype(r), None
    if k < .25: return "uint16", r.sample(WORDS, r.randint(2, 5))
    return d.pick(lambda q: no_obj(q) and (wide or not is_clu(q)))[1], None


@op("Panel")
def panel(d, name):
    r, p = d.p.r, d.p; cs = []
    for _ in range(r.randint(1, 3)):
        t, ring = ctype(d); cs.append(Ctl(p, t, ring=ring, xml=None))
    err = noerr(d); refs = {}; used = set()
    for _ in range(r.randint(2, 7)):
        c = r.choice(cs); k = r.choice(["prop"] * 4 + ["local"] * 3 + ["reinit", "terminal", "generic"])
        if p.sync and k not in p.sync: k = r.choice(p.sync)
        ref = None
        if r.random() < .5:
            if id(c) not in refs: refs[id(c)] = static_ref(d, c)
            ref = refs[id(c)]
        if k == "prop": err = prop(d, c, err, ref)
        elif k == "local": err = local(d, c, err, r.random() < .5)
        elif k == "reinit": err = reinit(d, c, err, ref)
        elif k == "generic":      # the same through a plain Control reference: Value is a variant
            if id(c) not in refs: refs[id(c)] = static_ref(d, c)
            n, co = feed(d, c.t); f = r.choice(["Value", SGNL])
            _, err, lab, vis = node(d, "Property Node", ' fields="read+Label.Text,write+%s,read+Visible" type="{LV.Control}"' % f,
                                    [("reference", refs[id(c)]), (NOERR, err), (f, n)], [("reference out", None, "wire"), ERR, ("Label.Text", "string", "show"), ("Visible", "bool", "show")],
                                    lambda c, _, v, co=co: (setattr(c, "val", co(v)), (c, 0, c.name, c.vis))[1])
        elif id(c) not in used:   # the control's own terminal, inside the sequence
            used.add(id(c)); w = c.ind
            n, co = feed(d, c.t) if w else (None, None)

            def body(b, bring, c=c, n=n, co=co, w=w):
                q = bring(n) if w else "%d.v" % p.new(); c.place(b.xml, b.uid, q); p.used.append("terminal in a sequence")
                b.ops.append((lambda e: setattr(c, "val", co(e[q]))) if w else (lambda e: e.__setitem__(q, c.val)))
                return [] if w else [(q, c.t, "control terminal in a sequence")]
            err = in_sequence(d, err, body)
    for c in cs:
        if id(c) not in used: c.place(p.top.xml, "root")
    code(d, err)


# --- Value Change events ------------------------------------------------------------------------
def konst(d, spelled, v, text, name="k"):
    n, u = "%d.v" % d.p.new(), d.p.new()
    d.xml.append('<Constant _name="%s" type=%s uid="%d" uid_parent="%s" value=%s outputs="value:%s"/>' % (name, quoteattr(spelled), u, d.uid, quoteattr(text), n))
    d.ops.append(lambda e: e.__setitem__(n, v)); return n


def loop_xml(d, u, i, b): d.xml.append('<Structure _name="While Loop" count="%s" uid="%d" uid_parent="%s">%s</Structure>' % (i, u, d.uid, "\n".join(b.xml)))


def shift(b, u, src, inner, nxt, out):
    a, l, x = b.p.new(), b.p.new(), b.p.new()
    b.xml.append('<ShiftReg uid="%d" uid_parent="%d"><Left inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/><Right inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/></ShiftReg>' % (a, u, src, inner, l, a, nxt, out, x, a))


def frame_tunnels(fb, f, pairs_, side="Out"):
    for j, n in enumerate(pairs_): fb.xml.append('<Tunnel _id="%s%d" %s="value:%s" uid="%d" uid_parent="%d"/>' % (side, j + 1, "inputs" if side == "Out" else "outputs", n, fb.p.new(), f))


@op("Panel Events")
def panel_events(d, name):
    """Controls written with Value (Signaling), before the event loop or beside it; user events between them."""
    if d.depth: raise Skip()
    r, p = d.p.r, d.p; tag = p.new(); beside = r.random() < .4; top = p.top.xml
    cs = [Ctl(p, t, ring=ring, name="%s%d%s" % (r.choice(["go", "Set ", "v_"]), tag, "ABCDE"[k]), ind=False) for k, (t, ring) in enumerate(ctype(d) for _ in range(r.randint(1, 4)))]
    if len(cs) > 1 and r.random() < .5: cs[1] = Ctl(p, cs[0].t, ring=cs[0].ring, name=cs[1].name, ind=False)
    quit_ = Ctl(p, "bool", name="quit%d" % tag, ind=False, value=False); by_time = not beside and r.random() < .3
    groups = [[c] for c in cs]
    if len(cs) > 1 and r.random() < .7: groups = [cs[:2]] + [[c] for c in cs[2:]]
    err = noerr(d); refs = {}; ues = []; reg = None
    if r.random() < .4:
        for k in range(r.randint(1, 2)):
            t = d.pick(no_obj)[1]; nm = "Ev%d%s" % (tag, "XY"[k]); n = konst(d, spell(t), 0, lit(t, default(t)), nm)
            ref, err = raw(d, "Create User Event", [("user event datatype", n), ("error in", err)], [("user event", None, "wire"), ERR], lambda *_: (0, 0)); ues.append((nm, t, ref))
        reg, err = raw(d, "Register For Events", [(NOERR, err)] + [("event source", x[2]) for x in ues], [("event registration refnum", None, "wire"), ERR], lambda *_: (0, 0))
    log = []; d.ops.append(lambda e: log.clear()); start = err

    def signal(dd, c, err, v=None):
        """Write c with Value (Signaling) through a random route; logs (control, old, new)."""
        n, co = v or feed(dd, c.t); how = r.choice(["link", "ref", "control"]); I = []; k = cls(c.t, c.ring)
        if how != "link":
            if (dd.uid, id(c)) not in refs: refs[dd.uid, id(c)] = static_ref(dd, c)
            I = [("reference", refs[dd.uid, id(c)])]
            if how == "control": k = "LV.Control"

        def f(*a): old = c.val; c.val = co(a[-1]); log.append((c, old, c.val)); return (0,)
        return node(dd, "Property Node", ' fields="write+%s" type="{%s}"%s' % (SGNL, k, ' link="%s"' % c.name if how == "link" else ""), I + [(NOERR, err), (SGNL, n)], [ERR], f)[0]
    fires = r.randint(1, 7)
    for _ in range(fires):
        k = r.random()
        if ues and k < .3:
            i = r.randrange(len(ues)); v = d.pick(lambda q: q == ues[i][1])[0]
            err = raw(d, "Generate User Event", [("user event", ues[i][2]), ("event data cluster", v), ("error in", err)], [("user event out", None, ""), ERR], lambda _, v, *__, i=i: (log.append((i, None, v)), 0))[1]
        elif k < .45 and not beside: err = prop(d, r.choice(cs), err, only=[("write", "Value")])      # silent, but the next OldVal
        else: err = signal(d, r.choice(cs), err)
    if not by_time: err = signal(d, quit_, err, (d.const("bool", True)[0], lambda x: x))
    fired = err
    # --- the loop
    u = p.new(); b = Diagram(p, str(u), 1); i = "%d.v" % p.new(); ms = d.const("int32", 80 if by_time else 2500)[0] if by_time or r.random() < .6 else ""
    ei = start if beside else fired; mi = tun(b, ms, 2) if ms else ""; ri = tun(b, reg, 3) if reg else None
    regs = []
    for _ in range(r.randint(1, 3)):
        s, t = d.pick(lambda t: True); regs.append((s, t, "%d.v" % p.new()))
    es = p.new(); xs = []; e0, e1, e2 = ("%d.v" % p.new() for _ in range(3))
    if ri: xs.append('<Tunnel _id="In%d" inputs="value:%s" uid="%d" uid_parent="%d"/>' % (len(regs) + 2, ri, p.new(), es))
    xs += ['<Tunnel _id="In%d" inputs="value:%s" uid="%d" uid_parent="%d"/>' % (j + 1, n, p.new(), es) for j, n in enumerate([e0] + [x[2] for x in regs])]
    kinds = [("c", g) for g in groups] + [("u", j) for j in range(len(ues))] + ([("q", None)] if not by_time else []) + [("t", None)]
    head = kinds[:-1]; r.shuffle(head); kinds = head + kinds[-1:]
    frames = {}
    for kind, g in kinds:
        f = p.new(); fb = Diagram(p, str(f), 2); st = [fb.net(x[1]) for x in regs]; fe = "%d.v" % p.new()
        fe0 = fe; frame_tunnels(fb, f, [fe] + st, "In"); pay = []; who = fb.const("string", {"q": "quit", "t": "timeout"}.get(kind, "u%s" % (g[0].name if isinstance(g, list) else g)))[0]
        if ri: fb.xml.append('<Tunnel _id="In%d" outputs="value:" uid="%d" uid_parent="%d"/>' % (len(regs) + 2, p.new(), f))
        if kind == "u":
            nm, t, _ = ues[g]; pay = [(fn, fb.net(ft), None) for fn, ft in t[1]] if is_clu(t) else [(nm, fb.net(t), None)]; sel = " <%s>\\3A User Event " % nm
        elif kind == "t": sel = " Timeout "
        else:
            g = [quit_] if kind == "q" else g; same = len({(spell(c.t), tuple(c.ring or ())) for c in g}) == 1
            sel = " %s\\3A Value Change " % "\\2C ".join('"%s"' % c.name for c in g) if r.random() < .5 else "; ".join(' "%s"\\3A Value Change ' % c.name for c in g)
            pay = [(fn, "%d.v" % p.new() if is_enum(g[0].t) else fb.net(g[0].t), None) for fn in r.sample(["OldVal", "NewVal"], r.randint(1, 2))] if same else []
            if kind == "c" and (len(g) > 1 or r.random() < .5): pay.append(("CtlRef", "%d.v" % p.new(), None))
        extra = [x for x in ("Source", "Type", "Time") if r.random() < .5]; pf = extra + [x[0] for x in pay]
        if r.random() < .5: r.shuffle(pf)
        by = {x[0]: x[1] for x in pay}
        if pay or r.random() < .3:
            if not pf: pf = ["Time"]
            fb.xml.append('<Node _name="Event Data Node" fields="%s" outputs="%s" uid="%d" uid_parent="%d"/>' % (",".join(pf), ",".join("%s:%s" % (x, by.get(x, "")) for x in pf), p.new(), f))
        if kind in "cq":
            for fn, n, _ in pay:
                if fn != "CtlRef" and is_enum(g[0].t): shown(fb, n, g[0].t)
        if "CtlRef" in by:
            k = cls(g[0].t, g[0].ring) if len({cls(c.t, c.ring) for c in g}) == 1 and r.random() < .6 else "LV.Control"
            who, fe = node(fb, "Property Node", ' fields="read+Label.Text" type="{%s}"' % k, [("reference", by["CtlRef"]), (NOERR, fe)], [("Label.Text", "string", "show"), ERR], lambda c, _: (c.name, 0))
        if kind == "c" and len(g) == 1 and not beside and r.random() < .5:      # the control's own terminal: its value NOW
            q = "%d.v" % p.new(); g[0].place(fb.xml, f, q); g[0].placed = True; fb.ops.append(lambda e, q=q, c=g[0]: e.__setitem__(q, c.val))
            if not is_enum(g[0].t): fb.nets.append((q, g[0].t)); p.types[q] = spell(g[0].t); p.maker[q] = "control terminal in its event frame"
            else: shown(fb, q, g[0].t)
        fill(fb, r.randint(0, 3))
        outs = [fb.pick(lambda q: q == x[1])[0] for x in regs]; stop = fb.const("bool", kind in "qt")[0]
        frame_tunnels(fb, f, [fe] + outs + [who, stop]); frames[kind, id(g) if kind == "c" else g if kind == "u" else 0] = (fb, [fe0] + st, pay, outs, who, kind)
        xs.append('<CaseFrame selector=%s uid="%d" uid_parent="%d">%s</CaseFrame>' % (quoteattr(sel), f, es, "\n".join(fb.xml)))
    on = ["%d.v" % p.new() for _ in range(len(regs) + 3)]
    for j, n in enumerate(on): xs.append('<Tunnel _id="Out%d" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (j + 1, n, p.new(), es))
    b.xml.append('<Structure _name="Event Structure" timeoutin="%s" uid="%d" uid_parent="%d">%s</Structure>' % (mi, es, u, "\n".join(xs)))
    b.xml.append('<Condition inputs="value:%s" uid="%d" uid_parent="%d" value="stop"/>' % (on[-1], p.new(), u))
    shift(b, u, ei, e0, on[0], e2); fin = []
    for (s, t, inn), n in zip(regs, on[1:]): o = d.net(t); fin.append(o); p.maker[o] = "event loop shift register"; shift(b, u, s, inn, n, o)
    tr = d.net(arr("string")); p.maker[tr] = "event trace"
    b.xml.append('<Tunnel _id="Out1" mode="index" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (on[-2], tr, p.new(), u))
    loop_xml(d, u, i, b); p.used += ["Event Structure", "beside" if beside else "after"]
    for c in cs + [quit_]:
        if not hasattr(c, "placed"): c.place(top, "root")

    def run(e):
        s = [e[x[0]] for x in regs]; trace = []
        for c, old, new in log + ([("t", None, None)] if by_time else []):
            key = ("t", 0) if c == "t" else ("u", c) if isinstance(c, int) else ("q", 0) if c is quit_ else ("c", next(id(g) for g in groups if c in g))
            fb, st, pay, outs, who, kind = frames[key]; q = dict(zip(st, [0] + s))
            if kind == "u": q.update(zip([x[1] for x in pay], new if is_clu(ues[c][1]) else [new]))
            else: q.update({n: {"OldVal": old, "NewVal": new, "CtlRef": c}[fn] for fn, n, _ in pay})
            fb.run(q); s = [q[n] for n in outs]; trace.append(q[who])
        e.update(zip(fin, s)); e[tr] = trace; e[e2] = 0
    d.ops.append(run)
    err = e2
    if beside: err = raw(d, "Merge Errors", [("error in", e2), ("error in", fired)], [ERR], lambda *_: (0,))[0]
    if reg: err = raw(d, "Unregister For Events", [("event registration refnum", reg), ("error in", err)], [ERR], lambda *_: (0,))[0]
    for _, _, ref in ues: err = raw(d, "Destroy User Event", [("user event", ref), ("error in", err)], [ERR], lambda *_: (0,))[0]
    code(d, err)


# --- the classic loops --------------------------------------------------------------------------
def pick_or(b, t):
    try: return b.pick(lambda q: q == t)[0]
    except Skip: return b.const(t)[0]


def cased(b, sel, st, labels, regs_in, body, extra):
    """A Case Structure on an enum or string wire inside loop body b. labels: one list of items per frame, None the
    Default. body(k, frame, inner nets) returns the frame's outputs, len(regs_in) + extra of them."""
    p = b.p; u = p.new(); xs = ['<Tunnel _id="In%d" inputs="value:%s" uid="%d" uid_parent="%d"/>' % (j + 1, n, p.new(), u) for j, (n, _) in enumerate(regs_in)]; frames = []
    for k, items in enumerate(labels):
        f = p.new(); fb = Diagram(p, str(f), b.depth + 1); inner = [fb.net(t) if not is_enum(t) else "%d.v" % p.new() for _, t in regs_in]; frame_tunnels(fb, f, inner, "In")
        outs = body(k, fb, inner); frame_tunnels(fb, f, outs); frames.append((items, fb, inner, outs))
        xs.append('<CaseFrame selector=%s selectout="" uid="%d" uid_parent="%d">%s</CaseFrame>' % (quoteattr("Default" if items is None else ", ".join('"%s"' % x for x in items)), f, u, "\n".join(fb.xml)))
    on = ["%d.v" % p.new() for _ in range(len(regs_in) + extra)]
    for j, n in enumerate(on): xs.append('<Tunnel _id="Out%d" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (j + 1, n, p.new(), u))
    b.xml.append('<Structure _name="Case Structure" selectin="%s" uid="%d" uid_parent="%s">%s</Structure>' % (sel, u, b.uid, "\n".join(xs))); p.used.append("Case Structure")

    def run(e):
        v = e[sel]; v = st[-1][v] if is_enum(st) else v
        fr = next((x for x in frames if x[0] and v in x[0]), None) or next(x for x in frames if x[0] is None)
        q = dict(zip(fr[2], [e[n] for n, _ in regs_in])); fr[1].run(q); e.update(zip(on, [q[n] for n in fr[3]]))
    b.ops.append(run); return on


def grouped(r, names, default):
    """The case items: every name in a frame of its own or two together, the rest under Default."""
    left = names[:]; r.shuffle(left); out = []
    if default: out, left = [None], left[r.randint(1, 2):]
    while left: k = r.choice([1, 1, 2]); out.append(left[:k]); left = left[k:]
    r.shuffle(out); return out


def registers(d, n):
    regs = []
    for _ in range(n): s, t = d.pick(lambda t: True); regs.append((s, t, "%d.v" % d.p.new()))
    return regs


def finish_loop(d, b, u, i, regs, nxt, name, trace):
    fin = []
    for (s, t, inn), n in zip(regs, nxt): o = d.net(t); fin.append(o); d.p.maker[o] = name + " shift register"; shift(b, u, s, inn, n, o)
    tr = None
    if trace: tr = d.net(arr(trace[1])); d.p.maker[tr] = name + " trace"; b.xml.append('<Tunnel _id="Out1" mode="index" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (trace[0], tr, d.p.new(), u))
    return fin, tr


@op("State Machine")
def state_machine(d, name):
    if d.depth > 1: raise Skip()
    r, p = d.p.r, d.p; names = r.sample([w for w in WORDS if w != "Exit"], r.randint(2, 4)) + ["Exit"]
    st = enum(*names) if r.random() < .6 else "string"; val = lambda w: names.index(w) if is_enum(st) else w
    const = lambda b, w: konst(b, spell(st), val(w), str(val(w)))
    first = const(d, r.choice(names[:-1])); regs = registers(d, r.randint(1, 3)); u = p.new(); b = Diagram(p, str(u), d.depth + 1); i = b.net("int32"); cur = "%d.v" % p.new()
    b.nets += [(x[2], x[1]) for x in regs]; limit = r.randint(3, 9)
    cases = grouped(r, names, st == "string" or r.random() < .4); ns = "%d.v" % p.new()

    def body(k, fb, inner):
        fill(fb, r.randint(0, 3)); outs = [fb.pick(lambda q: q == x[1])[0] for x in regs]
        if r.random() < .5: nx = const(fb, r.choice(names))
        else:
            c = pick_or(fb, "bool"); t_, f_ = const(fb, r.choice(names)), const(fb, r.choice(names))
            nx = raw(fb, "Select", [("t", t_), ("s", c), ("f", f_)], [("s? t:f", None, "wire")], lambda x, c, y: (x if c else y,))[0]
        return outs + [nx, fb.const("bool", cases[k] == ["Exit"])[0]]
    on = cased(b, cur, st, cases, [(x[2], x[1]) for x in regs], body, 2)
    lim = b.node("Greater Or Equal?", [("x", i), ("y", b.const("int32", limit)[0])], [("x >= y?", "bool")], lambda x, y: (x >= y,))[0]
    stop = raw(b, "Or", [("x", on[-1]), ("y", lim)], [("x .or. y?", None, "wire")], lambda x, y: (x or y,))[0]
    b.xml.append('<Condition inputs="value:%s" uid="%d" uid_parent="%d" value="stop"/>' % (stop, p.new(), u))
    tn = raw(b, "To Long Integer", [("number", cur)], [("32bit integer", None, "wire")], lambda v: (v,))[0] if is_enum(st) else cur
    fin, tr = finish_loop(d, b, u, i, regs, on, "state machine", (tn, "int32" if is_enum(st) else "string"))
    last = "%d.v" % p.new(); shift(b, u, first, cur, on[-2], last); loop_xml(d, u, i, b); p.used.append("While Loop")

    def run(e):
        s = [e[x[0]] for x in regs]; v = e[first]; tl = []; k = 0
        while True:
            q = {i: k, cur: v}; q.update(zip([x[2] for x in regs], s)); b.run(q); tl.append(q[tn])
            s = [q[n] for n in on[:len(regs)]]; v = q[on[-2]]; k += 1
            if q[stop]: break
        e.update(zip(fin, s)); e[tr] = tl; e[last] = v
    d.ops.append(run)
    if is_enum(st): shown(d, last, st)
    else: d.nets.append((last, "string")); p.types[last] = "string"; p.maker[last] = "state machine last state"


@op("Command Consumer")
def consumer(d, name):
    """A producer loop beside a consumer that decides per command and stops on Exit; what is left stays in the queue."""
    if d.depth: raise Skip()
    r, p = d.p.r, d.p; names = r.sample([w for w in WORDS if w != "Exit"], r.randint(1, 4)) + ["Exit"]
    st = enum(*names) if r.random() < .5 else "string"; pt = d.pick(lambda t: no_obj(t) and not is_a2(t))[1]; val = lambda w: names.index(w) if is_enum(st) else w
    rec = ("clu", (("Cmd", st), ("Data", pt))); seq = [(val(r.choice(names[:-1])), p.value(pt)) for _ in range(r.randint(0, 6))] + [(val("Exit"), p.value(pt))] + [(val(r.choice(names)), p.value(pt)) for _ in range(r.randint(0, 2))]
    cmds = konst(d, "array{%s}" % spell(rec), seq, lit(arr(rec), seq)); sample = konst(d, spell(rec), 0, lit(rec, default(rec)))
    Q, err = raw(d, "Obtain Queue", [("element data type", sample), (NOERR, noerr(d))], [("queue out", None, "wire"), ERR], lambda *_: ({"q": []}, 0))
    # producer
    u = p.new(); b = Diagram(p, str(u), 1); i = "%d.v" % p.new(); qi = tun(b, Q, 1); ci = tun(b, cmds, 2, "index"); e0, pe = "%d.v" % p.new(), "%d.v" % p.new()
    if r.random() < .5:
        ms = konst(b, "uint32", 2, "2"); raw(b, "Wait (ms)", [("milliseconds to wait", ms)], [("millisecond timer value", None, "")], lambda *_: (0,))
    e1 = raw(b, "Enqueue Element", [("queue", qi), ("element", ci), (NOERR, e0)], [("queue out", None, ""), ERR], lambda Q, v, _: (Q, 0))[1]
    shift(b, u, err, e0, e1, pe); d.xml.append('<Structure _name="For Loop" count="%s" maxin="" maxout="" uid="%d" uid_parent="root">%s</Structure>' % (i, u, "\n".join(b.xml)))
    # consumer
    regs = registers(d, r.randint(1, 3)); u = p.new(); b = Diagram(p, str(u), 1); i = "%d.v" % p.new(); qi = tun(b, Q, 1); wait = tun(b, d.const("int32", 2500)[0], 2); e0, ce = "%d.v" % p.new(), "%d.v" % p.new()
    el, late, e1 = raw(b, "Dequeue Element", [("queue", qi), ("timeout in ms (-1)", wait), (NOERR, e0)], [("queue out", None, ""), ("element", None, "wire"), ("timed out?", None, "wire"), ERR], lambda *_: (0,) * 4)[1:]
    b.ops.clear(); cmd, data = node(b, "Unbundle By Name", ' fields="Cmd,Data"', [("input cluster", el)], [("Cmd", None, "wire"), ("Data", pt, "show")], lambda v: v)
    cases = grouped(r, names, st == "string" or r.random() < .3)

    def body(k, fb, inner):
        fill(fb, r.randint(0, 3)); return [fb.pick(lambda q: q == x[1])[0] for x in regs] + [inner[-1], fb.const("bool", cases[k] == ["Exit"])[0]]
    if any(c and "Exit" in c and len(c) > 1 for c in cases) or not any(c and "Exit" in c for c in cases):      # Exit gets a frame of its own
        cases = [c for c in ([x for x in c if x != "Exit"] if c else c for c in cases) if c or c is None] + [["Exit"]]
    on = cased(b, cmd, st, cases, [(x[2], x[1]) for x in regs] + [(data, pt)], body, 1)
    stop = raw(b, "Or", [("x", on[-1]), ("y", late)], [("x .or. y?", None, "wire")], lambda x, y: (x or y,))[0]
    b.xml.append('<Condition inputs="value:%s" uid="%d" uid_parent="%d" value="stop"/>' % (stop, p.new(), u)); shift(b, u, err, e0, e1, ce)
    tn = raw(b, "To Long Integer", [("number", cmd)], [("32bit integer", None, "wire")], lambda v: (v,))[0] if is_enum(st) else cmd
    fin, tr = finish_loop(d, b, u, i, regs, on, "consumer", (tn, "int32" if is_enum(st) else "string")); loop_xml(d, u, i, b)

    def run(e):
        s = [e[x[0]] for x in regs]; todo = list(seq); tl = []
        while True:
            q = {el: todo.pop(0), late: False}; q.update(zip([x[2] for x in regs], s)); b.run(q); s = [q[n] for n in on[:len(regs)]]; tl.append(q[tn])
            if q[stop]: break
        e.update(zip(fin, s)); e[tr] = tl; e[pe] = e[ce] = 0; e[Q]["q"] = todo
    d.ops.append(run)
    m = raw(d, "Merge Errors", [("error in", pe), ("error in", ce)], [ERR], lambda *_: (0,))[0]
    left, m = raw(d, "Release Queue", [("queue", Q), (NOERR, m)], [("queue name", None, ""), ("remaining elements", None, "wire"), ERR], lambda Q, _: ("", list(Q["q"]), 0))[1:]
    raw(d, "Array Size", [("array", left)], [("size(s)", "int32", "show")], lambda x: (len(x),)); code(d, m)


@op("Stopped Loop")
def stopped(d, name):
    """A second loop polls a notifier or a stop flag's local variable until the first loop is done."""
    if d.depth: raise Skip()
    r, p = d.p.r, d.p; by = r.choice(["notifier", "local"]); s, t = d.pick(lambda q: q[0] == "obj" or "'obj'" not in repr(q)); err = noerr(d); X = ERR
    flag = Ctl(p, "bool", name="stop%d" % p.new(), value=False, ind=r.random() < .5); res = Ctl(p, t, name="res%d" % p.new(), ind=True)
    if by == "notifier": N, err = raw(d, "Obtain Notifier", [("notification data type", s), (NOERR, err)], [("notifier out", None, "wire"), X], lambda *_: (0, 0))
    # first loop: some work, then the word
    n = d.const("int32", r.randint(1, 4))[0]; u = p.new(); b = Diagram(p, str(u), 1); i = b.net("int32"); v0 = b.net(t)
    fill(b, r.randint(0, 3)); nx = b.pick(lambda q: q == t)[0]; ms = konst(b, "uint32", 3, "3"); raw(b, "Wait (ms)", [("milliseconds to wait", ms)], [("millisecond timer value", None, "")], lambda *_: (0,))
    out = d.net(t); p.maker[out] = "working loop shift register"; shift(b, u, s, v0, nx, out)
    d.xml.append('<Structure _name="For Loop" count="%s" maxin="%s" maxout="" uid="%d" uid_parent="root">%s</Structure>' % (i, n, u, "\n".join(b.xml)))

    def work(e):
        v = e[s]
        for k in range(e[n]): q = {i: k, v0: v}; b.run(q); v = q[nx]
        e[out] = v
    d.ops.append(work)
    if by == "notifier": sent = raw(d, "Send Notification", [("notifier", N), ("notification", out), (NOERR, err)], [("notifier out", None, ""), X], lambda *_: (0, 0))[1]
    else:       # the result first, then the flag: ordered by a sequence
        u = p.new(); fb = Diagram(p, str(u), 1); a = tun(fb, out, 1); en = tun(fb, err, 2); e2 = "%d.v" % p.new()
        fb.xml.append('<Node _name="Local Variable" element="%s" inputs="%s:%s" uid="%d" uid_parent="%d"/>' % (res.name, res.name, a, p.new(), u))
        fb.xml.append('<Tunnel _id="Out1" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (en, e2, p.new(), u))
        d.xml.append('<Structure _name="Flat Sequence Frame" uid="%d" uid_parent="root">%s</Structure>' % (u, "\n".join(fb.xml)))
        d.ops.append(lambda e: e.__setitem__(e2, 0))
        true = d.const("bool", True)[0]
        sent = node(d, "Property Node", ' fields="write+Value" type="{LV.Boolean}" link="%s"' % flag.name, [(NOERR, e2), ("Value", true)], [X], lambda *_: (0,))[0]
    # second loop
    u = p.new(); b2 = Diagram(p, str(u), 1); j = "%d.v" % p.new(); e0, le = "%d.v" % p.new(), "%d.v" % p.new(); got = d.net(t); p.maker[got] = "polling loop's last value"; seen = "%d.v" % p.new()
    if by == "notifier":
        Ni, w = tun(b2, N, 1), tun(b2, d.const("int32", 5)[0], 2)
        late, e1 = raw(b2, "Wait on Notification", [("notifier", Ni), ("timeout in ms (-1)", w), (NOERR, e0)], [("notifier out", None, ""), ("notification", None, "wire"), ("timed out?", None, "wire"), X], lambda *_: (0,) * 4)[2:]
        val = b2.xml[-1].split("notification:")[-1].split(",")[0]; cont, how = late, ""
    else:
        ms = konst(b2, "uint32", 2, "2"); raw(b2, "Wait (ms)", [("milliseconds to wait", ms)], [("millisecond timer value", None, "")], lambda *_: (0,)); val, cont = "%d.v" % p.new(), "%d.v" % p.new(); how = ' value="stop"'
        # the flag is read BEFORE the result, so the last result read is the final one
        sq = p.new(); sb = Diagram(p, str(sq), 2); fl, fo, k0 = "%d.v" % p.new(), "%d.v" % p.new(), "%d.v" % p.new()
        sb.xml.append('<Node _name="Local Variable" element="%s" outputs="%s:%s" uid="%d" uid_parent="%d"/>' % (flag.name, flag.name, fl, p.new(), sq)); sb.xml.append('<Tunnel _id="Out1" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (fl, cont, p.new(), sq))
        b2.xml.append('<Structure _name="Flat Sequence Frame" uid="%d" uid_parent="%d">%s</Structure>' % (sq, u, "\n".join(sb.xml)))
        sq = p.new(); sb = Diagram(p, str(sq), 2); x = tun(sb, cont, 1); iv = "%d.v" % p.new(); e1 = e0
        sb.xml.append('<Node _name="Local Variable" element="%s" outputs="%s:%s" uid="%d" uid_parent="%d"/>' % (res.name, res.name, iv, p.new(), sq)); sb.xml.append('<Tunnel _id="Out1" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (iv, val, p.new(), sq))
        b2.xml.append('<Structure _name="Flat Sequence Frame" uid="%d" uid_parent="%d">%s</Structure>' % (sq, u, "\n".join(sb.xml)))
        flag.place(p.top.xml, "root", ""); res.place(p.top.xml, "root", "")
    b2.xml.append('<Condition inputs="value:%s" uid="%d" uid_parent="%d"%s/>' % (cont, p.new(), u, how)); shift(b2, u, err, e0, e1, le)
    b2.xml.append('<Tunnel _id="Out1" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (val, got, p.new(), u)); loop_xml(d, u, j, b2)
    d.ops.append(lambda e: e.update({got: e[out], le: 0}))
    m = raw(d, "Merge Errors", [("error in", sent), ("error in", le)], [X], lambda *_: (0,))[0]
    if by == "notifier": m = raw(d, "Release Notifier", [("notifier", N), (NOERR, m)], [("notifier name", None, ""), ("last notification", None, ""), X], lambda *_: (0,) * 3)[2]
    code(d, m); p.used.append("Stopped Loop by " + by)


@op("Latch")
def latch(d, name):
    """A latched button: VI Server may not write it (Error 1193), its terminal reads TRUE once and falls back."""
    if d.depth: raise Skip()
    p = d.p; how = d.p.r.choice(["latched", "latchWhenReleased", "latchUntilReleased"]); c = Ctl(p, "bool", name="latch%d" % p.new(), ind=False, value=False, attrs=' style="%s"' % how); c.place(p.top.xml, "root")
    v = d.const("bool", True)[0]; f = p.r.choice(["Value", SGNL])
    e = node(d, "Property Node", ' fields="write+%s" type="{LV.Boolean}" link="%s"' % (f, c.name), [(NOERR, noerr(d)), (f, v)], [ERR], lambda *_: (1193,))[0]; code(d, e)


@op("Numeric Panel")
def numeric_panel(d, name):
    """Entry limits and the displayed text of a numeric: limits bind what a PERSON enters, a written Value passes them."""
    if d.depth: raise Skip()
    p, r = d.p, d.p.r; t = r.choice(["int32", "double"]); c = Ctl(p, t, name="num%d" % p.new(), ind=False); c.place(p.top.xml, "root")
    lo, hi = sorted(r.sample(range(-50, 50), 2)); a, b = d.const("double", float(lo))[0], d.const("double", float(hi))[0]; v = d.const(t, (int if t == "int32" else float)(r.randint(-200, 200)))[0]
    L = "Data Entry Limits\\3A"
    e = node(d, "Property Node", ' fields="write+%sMinimum,write+%sMaximum,write+Value" type="{LV.Digital}" link="%s"' % (L, L, c.name), [(NOERR, noerr(d)), (L + "Minimum", a), (L + "Maximum", b), ("Value", v)], [ERR], lambda *_: (0,))[0]
    outs = [ERR, (L + "Minimum", "double", "show"), (L + "Maximum", "double", "show"), ("Value", t, "show")]; fields = "read+%sMinimum,read+%sMaximum,read+Value" % (L, L)
    if t == "int32": outs.append(("Numeric Text.Text", "string", "show")); fields += ",read+Numeric Text.Text"
    out = node(d, "Property Node", ' fields="%s" type="{LV.Digital}" link="%s"' % (fields, c.name), [(NOERR, e)], outs, lambda _: (0,))
    d.ops[-1] = lambda q: q.update(zip(out, [0, q[a], q[b], q[v], str(q[v])]))
    code(d, out[0])
