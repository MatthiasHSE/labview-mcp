"""Structures beyond the plain loops and cases (in place, disable, sequences, stacked registers, error cases,
collecting tunnels, parallel loops), and the values they are used with: maps, sets, variants, references, errors."""
import generate
from generate import *
from generate import tunnels_in, raw, tun, fill
from xml.sax.saxutils import quoteattr

generate.STRUCT += ["In Place", "Disable", "Flat Sequence", "Stacked Registers", "Error Case", "Collect", "Parallel For"]
PAIRS = ["inout", "array", "array2", "cluster", "split", "dvr", "variant", "map"]
generate.PARTS += PAIRS + ["Build Set"]
ERR = ("clu", (("status", "bool"), ("code", "int32"), ("source", "string")))
X = ("error out", None, "wire")
simple = lambda t: not is_arr(t) and not is_a2(t)


def exactly(d, t):
    """A net of type t, or a new constant of it."""
    try: return d.pick(lambda q: q == t)[0]
    except Skip: return d.const(t)[0]


def outs_of(d, body, u, n, maker):
    got = []
    for k in range(n):
        s, t = body.pick(lambda q: True); on = d.net(t); got.append((s, on)); d.p.maker[on] = maker
        body.xml.append('<Tunnel _id="Out%d" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%s"/>' % (k + 1, s, on, d.p.new(), u))
    return got


# --- error clusters -----------------------------------------------------------------------------
@op("Error Value")
def errval(d, name):
    r = d.p.r; s, c = r.choice([(False, 0), (False, 0), (True, 5000), (True, 7), (False, 42), (False, 1003), (True, 0), (True, -200279)])
    d.const(ERR, (s, c, "" if not (s or c) else r.choice(["", "here", "A B"])), r.random() < .5)


@op("Merge Errors")
def merge(d, name):
    n = [exactly(d, ERR) for _ in range(d.p.r.randint(2, 4))]

    def f(*v): return (next((x for x in v if x[0]), next((x for x in v if x[1]), v[0])),)     # neither error nor warning: the FIRST one, source and all
    d.node(name, [("error in", x) for x in n], [("error out", ERR)], f)


@op("Error Fields")
def errfields(d, name):
    c = exactly(d, ERR); k = d.p.r.sample(range(3), d.p.r.randint(1, 3)); at = ' fields="%s"' % ",".join(ERR[1][i][0] for i in k)
    if d.p.r.random() < .5: d.node("Unbundle By Name", [("input cluster", c)], [ERR[1][i] for i in k], lambda v: tuple(v[i] for i in k), at)
    else:
        src = [d.pick(lambda q, i=i: q == ERR[1][i][1])[0] for i in k]

        def f(*v):
            q = list(v[-1])
            for i, x in zip(k, v): q[i] = x
            return (tuple(q),)
        d.node("Bundle By Name", [(ERR[1][i][0], s) for i, s in zip(k, src)] + [("input cluster", c)], [("output cluster", ERR)], f, at)


@op("Error Logic")
def errlogic(d, name):
    c = exactly(d, ERR); k = d.p.r.choice(["Not", "And", "Or"])
    if k == "Not": return d.node(k, [("x", c)], [(".not. x?", "bool")], lambda v: (not v[0],))
    b = exactly(d, "bool"); f = (lambda x, y: x[0] and y) if k == "And" else (lambda x, y: x[0] or y)
    d.node(k, [("x", c), ("y", b)], [("x .%s. y?" % k.lower(), "bool")], lambda x, y: (f(x, y),))


@op("Error Case")
def errcase(d, name):
    r, u = d.p.r, d.p.new(); s = exactly(d, ERR); ins = [d.pick(lambda t: True) for _ in range(r.randint(1, 3))]
    xml = ['<Tunnel _id="In%d" inputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, n, d.p.new(), u) for k, n in enumerate([s] + [n for n, _ in ins])]
    types = [ERR] + [d.pick(lambda t: True)[1] for _ in range(r.randint(1, 2))]; unw = [r.random() < .3 for _ in types]; bodies = {}
    for lab in r.sample(["No Error", "Error"], 2):
        f = d.p.new(); b = Diagram(d.p, str(f), d.depth + 1); inner = [b.net(t) for t in [ERR] + [t for _, t in ins]]
        for k, q in enumerate(inner): b.xml.append('<Tunnel _id="In%d" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, q, d.p.new(), f))
        fill(b, r.randint(0, 4)); outs = []
        for k, t in enumerate(types):
            q = "" if unw[k] and bodies and r.random() < .6 else exactly(b, t); outs.append(q)
            b.xml.append('<Tunnel _id="Out%d" inputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, q, d.p.new(), f))
        bodies[lab == "Error"] = (inner, b, outs)
        xml.append('<CaseFrame selector="%s" selectout="" uid="%d" uid_parent="%d">%s</CaseFrame>' % (lab, f, u, "\n".join(b.xml)))
    on = [d.net(t) for t in types]
    for k, n in enumerate(on):
        d.p.maker[n] = "Error Case tunnel" + (" default if unwired" if unw[k] else "")
        xml.append('<Tunnel _id="Out%d"%s outputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, ' cond="true"' if unw[k] else "", n, d.p.new(), u))
    d.xml.append('<Structure _name="Case Structure" selectin="%s" uid="%d" uid_parent="%s">%s</Structure>' % (s, u, d.uid, "\n".join(xml))); d.p.used.append(name)

    def run(e):
        inner, b, outs = bodies[bool(e[s][0])]; q = dict(zip(inner, [e[s]] + [e[n] for n, _ in ins])); b.run(q)
        for n, o, t in zip(on, outs, types): e[n] = q[o] if o else default(t)
    d.ops.append(run)


# --- disable structures and sequences -----------------------------------------------------------
@op("Disable")
def disable(d, name):
    r, u = d.p.r, d.p.new(); cond = r.random() < .5
    if cond:
        single = [("RUN_TIME_ENGINE==True", False), ("RUN_TIME_ENGINE==False", True), ("RUN_TIME_ENGINE!=True", True), ("TARGET_TYPE==Windows", True),
                  ("TARGET_TYPE!=Windows", False), ("TARGET_TYPE==RT", False)]

        def compound(depth):
            # a chain of 2-4 clauses joined by || and && (&& binds tighter), an operand now and then in parentheses
            terms = [compound(depth - 1) if depth and r.random() < .3 else r.choice(single) for _ in range(r.randint(2, 4))]
            terms = [("(%s)" % t if "||" in t or "&&" in t else t, v) for t, v in terms]; text, ors = terms[0][0], [[terms[0][1]]]
            for t, v in terms[1:]:
                j = r.choice(("||", "&&")); text += j + t
                if j == "||": ors.append([v])
                else: ors[-1].append(v)
            return text, any(all(x) for x in ors)
        labs = [("Default", None)] + [(t.replace("&", "&amp;"), v) for t, v in (r.sample(single, r.randint(1, 2)) if r.random() < .5 else [compound(1) for _ in range(r.randint(1, 2))])]
        r.shuffle(labs); live = next((i for i, x in enumerate(labs) if x[1]), next(i for i, x in enumerate(labs) if x[1] is None))
    else:
        labs = [("Enabled", True)] + [("Disabled", False)] * r.randint(1, 2); r.shuffle(labs); live = next(i for i, x in enumerate(labs) if x[1])
    ins = [d.pick(lambda t: True) for _ in range(r.randint(1, 3))]; types = [d.pick(lambda t: True)[1] for _ in range(r.randint(1, 3))]; bodies = []
    xml = ['<Tunnel _id="In%d" inputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, n, d.p.new(), u) for k, (n, _) in enumerate(ins)]
    for lab, _ in labs:
        f = d.p.new(); b = Diagram(d.p, str(f), d.depth + 1); inner = [b.net(t) for _, t in ins]
        for k, q in enumerate(inner): b.xml.append('<Tunnel _id="In%d" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, q, d.p.new(), f))
        fill(b, r.randint(0, 4)); outs = [exactly(b, t) for t in types]; bodies.append((inner, b, outs))
        for k, q in enumerate(outs): b.xml.append('<Tunnel _id="Out%d" inputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, q, d.p.new(), f))
        xml.append('<Diagram selector=" %s " uid="%d" uid_parent="%d">%s</Diagram>' % (lab, f, u, "\n".join(b.xml)))
    nm = ("Conditional" if cond else "Diagram") + " Disable Structure"; on = [d.net(t) for t in types]
    for k, n in enumerate(on):
        d.p.maker[n] = nm; xml.append('<Tunnel _id="Out%d" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, n, d.p.new(), u))
    d.xml.append('<Node _name="%s" uid="%d" uid_parent="%s">%s</Node>' % (nm, u, d.uid, "\n".join(xml))); d.p.used.append(nm)

    def run(e):
        inner, b, outs = bodies[live]; q = dict(zip(inner, [e[n] for n, _ in ins])); b.run(q)
        for n, o in zip(on, outs): e[n] = q[o]
    d.ops.append(run)


@op("Flat Sequence")
def flatseq(d, name):
    r, u = d.p.r, d.p.new(); frames, avail, seen = [], [], []           # avail: nets that left an earlier frame
    for k in range(r.randint(2, 4)):
        f = d.p.new(); b = Diagram(d.p, str(f), d.depth + 1); ins = []
        src = [d.pick(lambda t: True) for _ in range(r.randint(0 if avail else 1, 2))] + (r.sample(avail, r.randint(1, min(2, len(avail)))) if avail else [])
        for j, (s, t) in enumerate(dict.fromkeys(src)):
            q = b.net(t); ins.append((s, q)); b.xml.append('<Tunnel _id="In%d" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (j + 1, s, q, d.p.new(), f))
        fill(b, r.randint(1, 4)); outs = []
        for j in range(r.randint(1, 3)):
            s, t = b.pick(lambda q: True); n = "%d.v" % d.p.new(); d.p.types[n] = spell(t); outs.append((s, n)); avail.append((n, t)); d.p.maker[n] = "Flat Sequence frame %d" % k
            b.xml.append('<Tunnel _id="Out%d" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (j + 1, s, n, d.p.new(), f))
        frames.append((f, b, ins, outs))
    d.nets += avail
    d.xml.append('<Structure _name="Flat Sequence Frame" uid="%d" uid_parent="%s">%s</Structure>' % (
        u, d.uid, "\n".join('<Diagram label="frame %d" uid="%d" uid_parent="%d">%s</Diagram>' % (i, f, u, "\n".join(b.xml)) for i, (f, b, _, _) in enumerate(frames)))); d.p.used.append(name)

    def run(e):
        for _, b, ins, outs in frames:
            q = {i: e[s] for s, i in ins}; b.run(q)
            for s, n in outs: e[n] = q[s]
    d.ops.append(run)


# --- loops --------------------------------------------------------------------------------------
@op("Stacked Registers")
def stacked(d, name):
    r, u = d.p.r, d.p.new(); b = Diagram(d.p, str(u), d.depth + 1); wh = r.random() < .4; i = b.net("int32"); ins = tunnels_in(d, b, u, r.randint(1, 2), False); regs = []
    n = d.const("int32", r.choice([0, 1, 2, 3, 5]))[0] if not wh else b.const("int32", r.randint(0, 4))[0]
    fill(b, r.randint(0, 3)); own = list(b.nets)
    for _ in range(r.randint(1, 2)):
        t = d.pick(lambda t: True)[1]; m = r.randint(2, 4); un = None
        if r.random() < .25: un, t = r.choice(own)       # uninitialized: typed by a value that does not come from the register
        regs.append((t, [] if un else [exactly(d, t) for _ in range(m)], [b.net(t) for _ in range(m)], [d.p.new() for _ in range(3)], un))
    fill(b, r.randint(2, 6)); fin = []; keep = {}
    for t, init, left, (a, x, y), un in regs:
        nxt = un or b.pick(lambda q: q == t)[0]; o = d.net(t); fin.append((nxt, o)); d.p.maker[o] = "stacked register" + ("" if init else " uninitialized")
        if not init: d.p.trail.append((a, '<?lvmcp srtype uid="%d" type=%s?>' % (a, quoteattr(spell(t)))))
        b.xml.append('<ShiftReg uid="%d" uid_parent="%d"><Left inputs="%s" outputs="%s" uid="%d" uid_parent="%d"/><Right inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/></ShiftReg>' % (
            a, u, ",".join("value:" + s for s in init), ",".join("value:" + s for s in left), x, a, nxt, o, y, a))
    if wh:
        cond = b.node("Greater Or Equal?", [("x", i), ("y", n)], [("x >= y?", "bool")], lambda x, y: (x >= y,))[0]
        b.xml.append('<Condition inputs="value:%s" uid="%d" uid_parent="%d" value="stop"/>' % (cond, d.p.new(), u))
    d.xml.append('<Structure _name="%s Loop" count="%s"%s uid="%d" uid_parent="%s">%s</Structure>' % ("While" if wh else "For", i, "" if wh else ' maxin="%s" maxout=""' % n, u, d.uid, "\n".join(b.xml)))
    d.p.used.append(name)

    def run(e):
        st = [[e[s] for s in init] if init else keep.get(k, [default(t)] * len(left)) for k, (t, init, left, _, _) in enumerate(regs)]; k = 0
        while wh or k < e[n]:
            q = {i: k}; q.update((inner, e[s]) for s, inner, _ in ins)
            for (_, _, left, _, _), v in zip(regs, st): q.update(zip(left, v))
            b.run(q); st = [([q[nx]] + v)[:len(v)] for (nx, _), v in zip(fin, st)]; k += 1
            if wh and q[cond]: break
        for j, ((_, o), v) in enumerate(zip(fin, st)): e[o] = v[0]; keep[j] = v
    d.ops.append(run)


def add_dim(t): return arr2(t[1]) if is_arr(t) else arr(t)


def pad(rows, t):
    """Rows of one 2D array: LabVIEW pads the short ones."""
    w = max([len(x) for x in rows] or [0])
    if w * len(rows) > 10 ** 6: raise Skip()
    return [x + [default(t[1])] * (w - len(x)) for x in rows]


@op("Collect")
def collect(d, name):
    """A loop inside a loop, every output collected twice: index, concat, each with and without a condition."""
    r, u = d.p.r, d.p.new(); b = Diagram(d.p, str(u), d.depth + 1); i = b.net("int32"); rows = r.random() < .5
    src, st = d.pick(is_a2 if rows and any(is_a2(t) for _, t in d.nets) else is_arr); el = b.net(arr(st[1]) if is_a2(st) else st[1])
    b.xml.append('<Tunnel _id="In1" mode="index" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (src, el, d.p.new(), u))
    ins = []
    for k in range(r.randint(1, 2)):
        s, t = d.pick(lambda t: True); q = b.net(t); ins.append((s, q)); b.xml.append('<Tunnel _id="In%d" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 2, s, q, d.p.new(), u))
    fill(b, r.randint(2, 5)); outs = []
    for k in range(r.randint(2, 4)):
        mode = r.choice(["index", "index", "concat", "last"]); s, t = b.pick({"concat": lambda q: is_arr(q) or is_a2(q), "index": lambda q: not is_a2(q)}.get(mode, lambda q: True))
        cn = b.pick(lambda q: q == "bool")[0] if r.random() < .5 else None
        ot = add_dim(t) if mode == "index" else t; on = d.net(ot); outs.append((mode, s, cn, on, t)); d.p.maker[on] = "Collect %s%s%s" % ("cond " if cn else "", mode, " of arrays" if is_arr(t) else "")
        b.xml.append('<Tunnel _id="Out%d"%s%s inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, "" if mode == "last" else ' mode="%s"' % mode, ' cond="%s"' % cn if cn else "", s, on, d.p.new(), u))
    d.xml.append('<Structure _name="For Loop" count="%s" maxin="" maxout="" uid="%d" uid_parent="%s">%s</Structure>' % (i, u, d.uid, "\n".join(b.xml))); d.p.used.append(name)

    def run(e):
        res = [[] for _ in outs]
        for k, v in enumerate(e[src]):
            q = {i: k, el: v}; q.update((x, e[s]) for s, x in ins); b.run(q)
            for acc, (mode, s, cn, _, _) in zip(res, outs):
                if cn is None or q[cn]: acc.append(q[s])
        for acc, (mode, _, _, on, t) in zip(res, outs):
            if mode == "last": acc = acc[-1] if acc else default(t)
            elif mode == "concat": acc = [x for v in acc for x in v]; acc = pad(acc, t) if is_a2(t) else acc
            elif is_arr(t): acc = pad(acc, t)
            e[on] = acc
    d.ops.append(run)


@op("Parallel For")
def parfor(d, name):
    r, u = d.p.r, d.p.new(); b = Diagram(d.p, str(u), d.depth + 1); i = b.net("int32"); ins = tunnels_in(d, b, u, r.randint(1, 3), True); n = d.const("int32", r.randint(0, 6))[0]
    flat = b.p.pool; b.p.pool = [k for k in b.p.flat if k in ("Add", "Subtract", "Multiply", "Increment", "Select", "Equal?", "Array Size", "Merge Errors")] or ["Increment"]
    try: fill(b, r.randint(2, 5))
    finally: b.p.pool = flat
    outs = []
    for k in range(r.randint(1, 3)):
        s, t = b.pick(simple); on = d.net(arr(t)); outs.append((s, on)); d.p.maker[on] = "Parallel For tunnel"
        b.xml.append('<Tunnel _id="Out%d" mode="index" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, s, on, d.p.new(), u))
    d.xml.append('<Structure _name="For Loop" count="%s" maxin="%s" maxout="" uid="%d" uid_parent="%s">%s</Structure>' % (i, n, u, d.uid, "\n".join(b.xml)))
    d.p.used.append(name); d.p.trail.append((u, '<?lvmcp parallel uid="%d" workers="%d"?>' % (u, r.choice([2, 4, 8]))))

    def run(e):
        res = [[] for _ in outs]
        for k in range(min([e[n]] + [len(e[s]) for s, _, ix in ins if ix])):
            q = {i: k}; q.update((x, e[s][k] if ix else e[s]) for s, x, ix in ins); b.run(q)
            for acc, (s, _) in zip(res, outs): acc.append(q[s])
        for acc, (_, on) in zip(res, outs): e[on] = acc
    d.ops.append(run)


# --- in place element structure -----------------------------------------------------------------
def half(d, name, uid, ins, outs, attrs="", left=None):
    """One half of an In Place pair; outs are (terminal, net or ""). Answers its uid."""
    u = d.p.new()
    d.xml.append('<Node%s _name="%s"%s inputs=%s outputs=%s uid="%d" uid_parent="%s"/>' % (
        ' _id="%d"' % left if left else "", name, attrs, quoteattr(",".join("%s:%s" % x for x in ins)), quoteattr(",".join("%s:%s" % x for x in outs)), u, uid))
    return u


@op("In Place")
def inplace(d, name):
    r, u = d.p.r, d.p.new(); b = Diagram(d.p, str(u), d.depth + 1); before, pairs_, after = [], [], []
    net = lambda: "%d.v" % d.p.new()
    kinds = [k for k in ("inout", "inout", "array", "array", "array2", "cluster", "cluster", "split", "dvr", "variant", "map") if not d.p.sync or k in d.p.sync or not set(d.p.sync) & set(PAIRS)]
    for _ in range(r.randint(1, 3)):
        k = r.choice(kinds)
        try:
            if k == "inout": s, t = d.pick(lambda q: True); extra = None
            elif k == "array": s, t = d.pick(is_arr); extra = [d.const("int32", r.randint(0, 4))[0]]
            elif k == "array2": s, t = d.pick(is_a2); extra = [d.const("int32", r.randint(0, 2))[0] for _ in range(2)]
            elif k == "cluster": s, t = d.pick(lambda q: is_clu(q) and q[1][0][0] in ("A", "status")); extra = r.sample(range(len(t[1])), r.randint(1, len(t[1])))
            elif k == "split": s, t = d.pick(is_arr); extra = [d.const("int32", r.randint(0, 3))[0] for _ in range(r.randint(1, 3))]
            else: s, t = d.pick(lambda q: q in ("int32", "string", "double") if k == "map" else q[0] != "obj"); extra = None     # a class allows a reference to its data in its members only
        except Skip: continue
        d.p.used.append("In Place " + k); p = {"k": k, "s": s, "t": t, "x": extra}; pairs_.append(p)
        if k == "inout":
            p["in"] = [b.net(t)]; p["u"] = half(b, "In Place In / Out Element", u, [("value", s)], [("value", p["in"][0])])
        elif k in ("array", "array2"):
            p["in"] = [b.net(t[1])]; nm = [("index", extra[0])] if k == "array" else [("index (row)", extra[0]), ("index (col)", extra[1])]
            p["u"] = half(b, "Array Index / Replace Elements", u, [("array", s)] + nm, [("element", p["in"][0])])
        elif k == "cluster":
            f = [t[1][i] for i in extra]; p["in"] = [b.net(x) for _, x in f]
            p["u"] = half(b, "Unbundle / Bundle Elements", u, [("input cluster", s)], [(a, n) for (a, _), n in zip(f, p["in"])], ' fields="%s"' % ",".join(a for a, _ in f))
        elif k == "split":
            p["in"] = [b.net(t) for _ in range(len(extra) + 1)]
            p["u"] = half(b, "Array Split / Replace Subarrays", u, [("array", s)] + [("split length", x) for x in extra], [("element", x) for x in p["in"]])
        elif k == "dvr":
            ref, e0 = raw(d, "New Data Value Reference", [("data value", s)], [("data value reference", None, "wire"), X], lambda v: ([v], 0)); p["ref"] = ref
            p["in"] = [b.net(t)]; p["u"] = half(b, "Data Value Reference Read / Write Element", u, [("value", ref)], [("value", p["in"][0]), ("value", "")])
        elif k == "variant":
            p["v"] = raw(d, "To Variant", [("anything", s)], [("Variant", None, "wire")], lambda v: (v,))[0]; ty = d.const(t, default(t))[0]
            p["in"] = [b.net(t)]; p["u"] = half(b, "Variant To / From Element", u, [("Variant", p["v"]), ("type", ty)], [("data", p["in"][0]), ("error out", "")])
        else:
            m, kt, _ = new_map(d, t); key = exactly(d, kt); df = exactly(d, t); act = b.p.r.randint(0, 2); p.update(m=m, kt=kt, key=key, df=df, act=act)
            # an entry that is deleted: its `value` is a view into the map, and LabVIEW read freed memory wherever
            # else it was wired (559533057 for 4, no error), so nothing else gets it
            p["in"] = [b.net(t) if act != 2 else net()]; nf = b.net("bool"); p["nf"] = nf
            p["u"] = half(b, "Map Get / Replace Value", u, [("map", m), ("key", key), ("default value", df)], [("value", p["in"][0]), ("key not found?", nf)])
    if not pairs_: raise Skip()
    ins = tunnels_in(d, b, u, r.randint(0, 2), False); fill(b, r.randint(1, 5)); rights = []
    for p in pairs_:
        k, t = p["k"], p["t"]; out = d.net(t) if k not in ("dvr", "variant", "map") else net(); p["out"] = out; d.p.maker[out] = "In Place " + k
        want = [t[1]] if k[:5] == "array" else [t[1][i][1] for i in p["x"]] if k == "cluster" else [t] * len(p["in"])
        back = p["back"] = [(exactly(b, w) if k == "map" else b.pick(lambda q, w=w: q == w)[0]) for w in want]
        if k == "inout": a = ("In Place In / Out Element", [("value", back[0])], [("value", out)])
        elif k[:5] == "array": a = ("Array Index / Replace Elements", [("element", back[0])], [("array", out)])
        elif k == "cluster": a = ("Unbundle / Bundle Elements", [(t[1][i][0], n) for i, n in zip(p["x"], back)], [("output cluster", out)])
        elif k == "split": a = ("Array Split / Replace Subarrays", [("element", n) for n in back], [("array", out)] + [("split length", "")] * len(p["x"]))
        elif k == "dvr": p["err"] = net(); a = ("Data Value Reference Read / Write Element", [("value", back[0])], [("value", out), ("value", p["err"])])
        elif k == "variant": a = ("Variant To / From Element", [("data", back[0])], [("Variant", out), ("error out", "")])
        else:
            c = net(); b.xml.append('<Constant _name="action" type="uint32{Modify Entry only if found,Add or Modify Entry,Delete Entry}" value="%d" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (p["act"], c, d.p.new(), u))
            a = ("Map Get / Replace Value", [("value", back[0]), ("action", c)], [("map", out), ("key", ""), ("key not found?", "")])
        rights.append((a, p["u"]))
    outs = outs_of(d, b, u, r.randint(0, 2), "In Place tunnel")
    for (nm, i, o), left in rights: half(b, nm, u, i, o, left=left)
    d.xml.append('<Structure _name="In Place Element Structure" uid="%d" uid_parent="%s">%s</Structure>' % (u, d.uid, "\n".join(b.xml))); d.p.used.append("In Place Element Structure")

    def run(e):
        q = {inner: e[s] for s, inner, _ in ins}
        for p in pairs_:
            k, t, x = p["k"], p["t"], p["x"]; v = e[p["s"]]
            if k == "array": i = e[x[0]]; w = [v[i] if i < len(v) else default(t[1])]
            elif k == "array2": i, j = e[x[0]], e[x[1]]; w = [v[i][j] if i < len(v) and j < len(v[i]) else default(t[1])]
            elif k == "cluster": w = [v[i] for i in x]
            elif k == "split":
                w, at = [], 0
                for n in x: w.append(v[at:at + e[n]]); at += e[n]
                w.append(v[at:])
            elif k == "map": w = [e[p["m"]].get(e[p["key"]], e[p["df"]])]; q[p["nf"]] = e[p["key"]] not in e[p["m"]]
            else: w = [v]
            q.update(zip(p["in"], w))
        b.run(q)
        for p in pairs_:
            k, t, x = p["k"], p["t"], p["x"]; v = e[p["s"]]; w = [q[n] for n in p["back"]]
            if k == "array": i = e[x[0]]; v = v[:i] + w + v[i + 1:] if i < len(v) else v
            elif k == "array2":
                i, j = e[x[0]], e[x[1]]
                if i < len(v) and j < len(v[i]): v = [list(z) for z in v]; v[i][j] = w[0]
            elif k == "cluster":
                v = list(v)
                for i, z in zip(x, w): v[i] = z
                v = tuple(v)
            elif k == "split":           # LabVIEW keeps every piece's length: a shorter one is padded, a longer one cut
                sizes, at = [], 0
                for n in x + [None]: n = max(0, len(v) - at if n is None else min(e[n], len(v) - at)); sizes.append(n); at += n
                v = [z for y, n in zip(w, sizes) for z in (y + [default(t[1])] * n)[:n]]
            elif k == "dvr": v = [w[0]]; e[p["err"]] = 0
            elif k == "map":
                v = dict(e[p["m"]]); key = e[p["key"]]
                if p["act"] == 2: v.pop(key, None)
                elif p["act"] == 1 or key in v: v[key] = w[0]
            else: v = w[0]
            e[p["out"]] = v
        for s, on in outs: e[on] = q[s]
    d.ops.append(run)
    for p in pairs_:
        if p["k"] == "dvr": raw(d, "Delete Data Value Reference", [("data value reference", p["out"]), ("error in", p["err"])], [("data value", p["t"], "show"), ("error out", ERR, "show")], lambda v, _: (v[0], (False, 0, "")))
        elif p["k"] == "variant": from_variant(d, p["out"], p["t"])
        elif p["k"] == "map": show_map(d, p["out"], p["kt"], p["t"])


# --- maps and sets ------------------------------------------------------------------------------
VALS = {"string": ["", "a", "Ab", "x y", "42"], "int32": [-3, 0, 1, 7], "uint8": [0, 1, 200], "double": [-1.5, 0.0, 2.5, 1e6], "bool": [False, True]}
KEYS = ["string", "int32", "uint8", "double", "bool"]


def empty(d, ty):
    n, u = "%d.v" % d.p.new(), d.p.new()
    d.xml.append('<Constant _name="k%d" type="%s" uid="%d" uid_parent="%s" value="" outputs="value:%s"/>' % (u, ty, u, d.uid, n))
    d.ops.append(lambda e: e.__setitem__(n, {} if ty[0] == "m" else frozenset())); return n


def new_map(d, vt):
    r = d.p.r; kt = r.choice(KEYS)
    if r.random() < .5: return empty(d, "map{%s.key,%s.value}" % (spell(kt), spell(vt))), kt, vt
    n = r.randint(1, 3)
    # one key wired twice: which value stays is LabVIEW's business, so the keys are distinct constants
    ks = r.sample([x for x in VALS[kt]], min(n, len(VALS[kt]))); ins = [x for v in ks for x in (("key", d.const(kt, v)[0]), ("value", exactly(d, vt)))]
    return raw(d, "Build Map", ins, [("map", None, "wire")], lambda *v: (dict(zip(v[::2], v[1::2])),))[0], kt, vt


def over(d, coll, parts, get):
    """A For Loop that indexes a map or set and collects the parts of each entry."""
    u = d.p.new(); b = Diagram(d.p, str(u), d.depth + 1); q = tun(b, coll, 1, "index"); inner = [q]
    if len(parts) == 2:
        inner = ["%d.v" % d.p.new() for _ in parts]
        # by position: Build Map names the fields after its first pair's wires
        b.xml.append('<Node _name="Unbundle" inputs="cluster:%s" outputs="element:%s,element:%s" uid="%d" uid_parent="%d"/>' % (q, *inner, d.p.new(), u))
    on = []
    for k, (n, t) in enumerate(zip(inner, parts)):
        o = d.net(add_dim(t)); on.append((o, t)); d.p.maker[o] = "map or set tunnel"
        b.xml.append('<Tunnel _id="Out%d" mode="index" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, n, o, d.p.new(), u))
    d.xml.append('<Structure _name="For Loop" count="" maxin="" maxout="" uid="%d" uid_parent="%s">%s</Structure>' % (u, d.uid, "\n".join(b.xml)))

    def run(e):
        for (o, t), v in zip(on, get(e[coll])): e[o] = pad(v, t) if is_arr(t) else v
    d.ops.append(run)


def show_map(d, m, kt, vt):
    if is_a2(vt): return
    over(d, m, [kt, vt], lambda M: (sorted(M), [M[k] for k in sorted(M)]))


@op("Map")
def map_(d, name):
    r = d.p.r; vt = d.pick(lambda t: "'obj'" not in repr(t))[1]; m, kt, _ = new_map(d, vt)
    for _ in range(r.randint(1, 6)):
        k = r.choice(["ins"] * 3 + ["look", "look", "rem", "size", "empty", "maxmin"]); key = exactly(d, kt); M = ("map out", None, "wire")
        if k == "ins":
            def f(M, a, v): return {**M, a: v}, a in M, a in M and M[a] == v
            m = raw(d, "Insert Into Map", [("map in", m), ("key", key), ("value", exactly(d, vt))], [M, ("key already included?", "bool", "show"), ("value unchanged?", "bool", "show")], f)[0]
        elif k == "look":
            df = exactly(d, vt) if r.random() < .6 else ""
            raw(d, "Look In Map", [("map", m), ("key", key), ("default value", df)], [("value", vt, "show"), ("key not found?", "bool", "show")],
                lambda M, a, *df: (M.get(a, df[0] if df else default(vt)), a not in M))
        elif k == "rem":
            m = raw(d, "Remove From Map", [("map in", m), ("key", key)], [M, ("key not found?", "bool", "show"), ("value", vt, "show")],
                    lambda M, a: ({x: y for x, y in M.items() if x != a}, a not in M, M.get(a, default(vt))))[0]
        elif k == "size": raw(d, "Collection Size", [("collection", m)], [("size", "int32", "show")], lambda M: (len(M),))
        elif k == "empty": raw(d, "Empty Collection?", [("collection", m)], [("empty?", "bool", "show")], lambda M: (not M,))
        else: raw(d, "Read Map Max & Min Keys", [("map", m)], [("maximum", kt, "show"), ("minimum", kt, "show")], lambda M: (max(M), min(M)) if M else (default(kt),) * 2)
    show_map(d, m, kt, vt)


@op("Set")
def set_(d, name):
    r = d.p.r; t = r.choice(KEYS)
    if r.random() < .5: s = empty(d, "set{%s}" % spell(t))
    else: s = raw(d, "Build Set", [("element", exactly(d, t)) for _ in range(r.randint(1, 4))], [("set", None, "wire")], lambda *v: (frozenset(v),))[0]
    for _ in range(r.randint(1, 6)):
        k = r.choice(["ins"] * 3 + ["in", "in", "rem", "size", "empty", "maxmin"]); v = exactly(d, t); O = ("set out", None, "wire")
        if k == "ins": s = raw(d, "Insert Into Set", [("set in", s), ("element", v)], [O, ("already included?", "bool", "show")], lambda S, a: (S | {a}, a in S))[0]
        elif k == "in": raw(d, "Element of Set?", [("set", s), ("element", v)], [("found?", "bool", "show")], lambda S, a: (a in S,))
        elif k == "rem": s = raw(d, "Remove From Set", [("set in", s), ("element", v)], [O, ("not included?", "bool", "show")], lambda S, a: (S - {a}, a not in S))[0]
        elif k == "size": raw(d, "Collection Size", [("collection", s)], [("size", "int32", "show")], lambda S: (len(S),))
        elif k == "empty": raw(d, "Empty Collection?", [("collection", s)], [("empty?", "bool", "show")], lambda S: (not S,))
        else: raw(d, "Read Set Max & Min", [("set", s)], [("maximum", t, "show"), ("minimum", t, "show")], lambda S: (max(S), min(S)) if S else (default(t),) * 2)
    over(d, s, [t], lambda S: (sorted(S),))


# --- variants and references --------------------------------------------------------------------
def from_variant(d, v, t):
    ty = d.const(t, default(t))[0]
    raw(d, "Variant To Data", [("Variant", v), ("type", ty), ("error in", "")], [("data", t, "show"), ("error out", ERR, "show")], lambda x, _: (x, (False, 0, "")))


@op("Variant")
def variant(d, name):
    r = d.p.r; s, t = d.pick(lambda q: True); at = {}
    v = raw(d, "To Variant", [("anything", s)], [("Variant", None, "wire")], lambda x: ((x, {}),))[0]
    keys = ["count", "Name", "a b"]; tys = {k: d.pick(lambda q: True)[1] for k in keys}
    O = ("Variant out", None, "wire")
    for _ in range(r.randint(1, 6)):
        k = r.choice(["set"] * 3 + ["get", "get", "names", "del"]); nm = r.choice(keys); n = d.const("string", nm)[0]; ty = tys[nm]
        if k == "set": v = raw(d, "Set Variant Attribute", [("Variant", v), ("name", n), ("value", exactly(d, ty)), ("error in", "")], [O, ("replaced", "bool", "show"), ("error out", None, "")],
                               lambda V, a, x: ((V[0], {**V[1], a: x}), a in V[1], 0))[0]
        elif k == "del": v = raw(d, "Delete Variant Attribute", [("Variant", v), ("name (all attributes)", n), ("error in", "")], [O, ("found", "bool", "show"), ("error out", None, "")],
                                 lambda V, a: ((V[0], {x: y for x, y in V[1].items() if x != a}), a in V[1], 0))[0]
        elif k == "get": raw(d, "Get Variant Attribute", [("Variant", v), ("name", n), ("default value (empty Variant)", exactly(d, ty)), ("error in", "")],
                             [("value", ty, "show"), ("found", "bool", "show"), ("error out", None, "")], lambda V, a, df: (V[1].get(a, df), a in V[1], 0))
        else: raw(d, "Get Variant Attribute", [("Variant", v), ("name", ""), ("default value (empty Variant)", ""), ("error in", "")], [("names", arr("string"), "show"), ("error out", None, "")], lambda V: (sorted(V[1]), 0))
    ty = d.const(t, default(t))[0]
    raw(d, "Variant To Data", [("Variant", v), ("type", ty), ("error in", "")], [("data", t, "show"), ("error out", ERR, "show")], lambda V, _: (V[0], (False, 0, "")))


@op("Value Reference")
def dvr(d, name):
    s, t = d.pick(lambda q: q[0] != "obj")     # a class allows a reference to its data in its members only
    ref, err = raw(d, "New Data Value Reference", [("data value", s)], [("data value reference", None, "wire"), X], lambda v: (v, 0))
    raw(d, "Delete Data Value Reference", [("data value reference", ref), ("error in", err)], [("data value", t, "show"), ("error out", ERR, "show")], lambda v, _: (v, (False, 0, "")))
