"""Programs of several VIs: generated callees with random bodies and panes, functional globals that
keep a value between calls, typedef instances (`ctl=`), rings and enums. A callee is a file of its
own, `c<height>_s<seed>_<n>.xml` - compose.py builds the heights in order - and a typedef `t_s<seed>_<n>.xml`."""
import generate
from generate import *
from xml.sax.saxutils import quoteattr

generate.PARTS += ["typedef", "ring"]
ERR = "cluster{bool.status,int32.code,string.source}"
LEFT, RIGHT, MID = [0, 5, 7, 9], [4, 6, 8, 10], [1, 2, 3, 12, 13, 14]       # pattern 4833; error in 11, error out 15
LABELS = ["value", "x", "Gain (dB)", "rate, max", "mode: raw", "n", "data in", "Limit"]
ITEMS = [("Off", "Slow", "Fast"), ("Idle", "Go Fast", "Stop", "1st"), ("A", "B"), ("x, y", "x-y", "x..y", "z")]
MINE = {"SubVI", "SubVI state", "Enum maths", "Enum use", "typedef", "ring"}
simple = lambda t: not is_arr(t) and not is_a2(t)


def setup(p, d):
    """Enum nets, the program's typedefs, and what a control, constant or indicator wears."""
    was = p.decor; p.callees, p.level, p.heights, p.stateful_body, p.ctls = [], 0, [0], False, {}
    if not MINE & set(p.names + p.sync): return
    r = p.r
    for _ in range(r.randint(1, 2)):
        e = ("enum", r.choice(["uint8", "uint16", "uint16", "uint32"]), r.choice(ITEMS)); d.const(e)
        if r.random() < .5: d.const(e, control=True)
        if r.random() < .3: d.const(arr(e))
    if r.random() < .6:
        c = [t for _, t in d.nets if is_enum(t)] + [p.clu, "double", "int32", "string", ("clu", (("A", e), ("N", "int32"), ("L", arr("double"))))]
        for t in dict.fromkeys(r.sample(c, r.randint(1, 3))):   # not a set: its order changes per process
            n = "t_s%d_%d" % (p.seed, len(p.ctls)); p.ctls[t] = n
            p.files[n] = '<VI _name="%s.vi" description="A typedef."><Control _name="%s" type=%s uid="5001" uid_parent="root" value=%s outputs="value:"/></VI>' % (
                n, r.choice(["Mode", "Settings"]), quoteattr(spell(t)), quoteattr(lit(t, default(t))))
            d.const(t)

    def decor(t, v):
        if t in p.ctls and r.random() < .6:
            p.used.append("typedef"); return ' ctl="@DIR@\\5C%s.ctl"' % p.ctls[t]
        if t in ("uint8", "uint16", "int32", "uint32") and r.random() < .15:
            p.used.append("ring")
            if 0 <= v < 3: return ' style="Ring" items="Low,Mid range,High"'
            return ' style="Ring" items="Low,Mid range,High" values="[%d,%d,%d]"' % tuple(r.sample([v, 1 if v != 1 else 4, 120], 3) if v != 120 else (120, 1, 2))
        return was(t, v)
    p.decor = decor


generate.SETUP.append(setup)


def feeds(y, t):
    """May a wire of type y feed a subVI input of type t?"""
    if y == t: return True
    if is_arr(y) and is_arr(t): y, t = y[1], t[1]
    if y in NUM and t in NUM: return not (t == "single" and y in ("int64", "uint64"))
    return is_enum(y) and t in INTS


def coerced(y, t, v):
    if y == t: return v
    if is_arr(t): return [conv(t[1], x) for x in v]
    return conv(t, v)


class Callee:
    pass


def build(d, want, state):
    """A new callee with an input per type in `want`. `state`: its body keeps values between calls."""
    p, r = d.p, d.p.r; c = Callee(); c.state = state; c.err = state or r.random() < .3
    k = len(p.callees); p.callees.append(None)
    p.level += 1; p.heights.append(0); was, p.stateful_body = p.stateful_body, False
    try:
        b = Diagram(p, "root", 1); inside = r.random() < .15; trail = []
        slot = r.sample(LEFT + MID[:3], len(want)) if inside else sorted(r.sample(LEFT, len(want)))
        c.ins = []; names = r.sample(LABELS, len(want))
        for n, t, s in zip(names, want, slot):
            v = p.value(t); need = r.choice(["required", "recommended", "recommended", "optional"]); q = b.net(t); u = p.new()
            b.xml.append('<Control _name=%s type=%s uid="%d" uid_parent="root" value=%s outputs="value:%s" conIdx="%d" connection="%s"%s/>' % (
                quoteattr(esc(n)), quoteattr(spell(t)), u, quoteattr(lit(t, v)), q, s, need, p.decor(t, v)))
            c.ins.append((n, t, v, need == "required", q))
        for t in ["int32", "bool", "string", "double"]:
            if r.random() < .6: b.const(t)
        if state: keep(b, trail)
        fill(b, r.randint(1, 5))
        outs = [b.pick(lambda t: True) for _ in range(r.randint(1, 4))]
        c.outs = []; names = r.sample(LABELS, len(outs)); slot = r.sample(RIGHT + MID[3:], len(outs)) if inside else sorted(r.sample(RIGHT, len(outs)))
        for n, (q, t), s in zip(names, outs, slot):
            b.xml.append('<Indicator _name=%s type=%s uid="%d" uid_parent="root" value=%s inputs="value:%s" conIdx="%d" connection="%s"%s/>' % (
                quoteattr(esc(n)), quoteattr(spell(t)), p.new(), quoteattr(lit(t, p.value(t))), q, s, r.choice(["recommended", "optional"]), p.decor(t, default(t))))
            c.outs.append((n, t, q))
        if c.err:
            q = "%d.v" % p.new()
            b.xml.append('<Control _name="error in" type="%s" uid="%d" uid_parent="root" value="[false,0,]" outputs="value:%s" conIdx="11" connection="recommended"/>' % (ERR, p.new(), q))
            b.xml.append('<Indicator _name="error out" type="%s" uid="%d" uid_parent="root" value="[false,0,]" inputs="value:%s" conIdx="15" connection="recommended"/>' % (ERR, p.new(), q))
        r.shuffle(b.xml) if r.random() < .3 else None      # the order of elements means nothing
        c.name = "c%d_s%d_%d" % (p.heights[-1], p.seed, k); c.body = b
        body = "\n".join(b.xml)     # the structures' own trailer lines go with it
        p.files[c.name] = '<?xml version="1.0" encoding="UTF-8"?>\n<VI _name="%s.vi" description="A callee.">\n%s\n</VI>\n%s' % (c.name, body, "\n".join(trail + [x for u, x in p.trail if 'uid="%d"' % u in body]))
    finally:
        h = p.heights.pop(); p.level -= 1; p.stateful_body = was
    c.height = h; p.callees[k] = c
    return c


def keep(b, trail):
    """A loop with one or two uninitialised registers (a stacked one too), or a Feedback Node with no
    initializer on the top level: what a functional global is made of."""
    p, r = b.p, b.p.r; p.stateful_body = True
    pool = [t for _, t in b.nets] + ["int32", "double", "string"]
    if r.random() < .25:
        t = r.choice(pool); u, prev = p.new(), b.net(t); held = [default(t)]
        p.maker[prev] = "Feedback Node (uninitialised)"; p.used.append(p.maker[prev]); b.ops.append(lambda e: e.__setitem__(prev, held[0]))
        fill(b, r.randint(1, 4)); nxt = grow(b, b.pick(lambda q: q == t)[0], t)
        b.xml.append('<Node _name="Feedback Node" inputs="initializer:,next value:%s" outputs="previous value:%s" uid="%d" uid_parent="root"/>' % (nxt, prev, u))
        trail.append('<?lvmcp srtype uid="%d" type=%s?>' % (u, quoteattr(spell(t))))
        b.ops.append(lambda e: held.__setitem__(0, e[nxt]))
        p.stateful_body = False; return
    u = p.new(); s = Diagram(p, str(u), 2); i = s.net("int32"); wh = r.random() < .5
    ins = [(n, t, tun(s, n, k + 1)) for k, (n, t) in enumerate(b.nets)]
    s.nets += [(q, t) for _, t, q in ins]; n = r.choice([1, 1, 1, 0, 2, 3]); regs = []
    for _ in range(r.randint(1, 2)):
        t = r.choice(pool); regs.append((t, [s.net(t) for _ in range(r.choice([1, 1, 1, 2, 3]))], p.new(), p.new(), p.new()))
    for t, qs, *_ in regs: grow(s, qs[-1], t)
    fill(s, r.randint(1, 5))
    if wh:
        n = max(n, 1); lim = s.const("int32", n - 1)[0]
        cond = s.node("Greater Or Equal?", [("x", i), ("y", lim)], [("x >= y?", "bool")], lambda x, y: (x >= y,))[0]
        s.xml.append('<Condition inputs="value:%s" uid="%d" uid_parent="%d" value="stop"/>' % (cond, p.new(), u))
    nexts, outs = [], []
    for t, qs, a, l, w in regs:
        nxt = grow(s, s.pick(lambda q: q == t)[0], t); on = b.net(t); p.maker[on] = "uninitialised shift register"; p.used.append(p.maker[on]); nexts.append((nxt, on))
        f = lambda k: "value" + (str(k + 1) if k else "")
        s.xml.append('<ShiftReg uid="%d" uid_parent="%d"><Left inputs="%s" outputs="%s" uid="%d" uid_parent="%d"/><Right inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/></ShiftReg>' % (
            a, u, ",".join(f(k) + ":" for k in range(len(qs))), ",".join("%s:%s" % (f(k), q) for k, q in enumerate(qs)), l, a, nxt, on, w, a))
        trail.append('<?lvmcp srtype uid="%d" type=%s?>' % (a, quoteattr(spell(t))))
    for k in range(r.randint(0, 2)):
        q, t = s.pick(lambda q: True); on = b.net(t); p.maker[on] = "functional global tunnel"; outs.append((q, on, t))
        s.xml.append('<Tunnel _id="Out%d" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, q, on, p.new(), u))
    b.xml.append('<Structure _name="%s Loop" count="%s"%s uid="%d" uid_parent="root">%s</Structure>' % (
        "While" if wh else "For", i, "" if wh else ' maxin="%s" maxout=""' % b.const("int32", n)[0], u, "\n".join(s.xml)))
    held = [[default(t)] * len(qs) for t, qs, *_ in regs]

    def run(e):
        for _, on, t in outs: e[on] = default(t)
        for k in range(n):
            w = {i: k, **{q: e[o] for o, _, q in ins}}
            for h, (_, qs, *_) in zip(held, regs): w.update(zip(qs, h))
            s.run(w)
            for j, (nxt, _) in enumerate(nexts): held[j] = [w[nxt]] + held[j][:-1]
            for q, on, _ in outs: e[on] = w[q]
        for h, (_, on) in zip(held, nexts): e[on] = h[0]
    b.ops.append(run); p.stateful_body = False


def grow(d, prev, t):
    """A node that makes the next value of `prev` and a constant: the constant gives a kept value its
    TYPE - registers and polymorphic nodes in a ring have none in LabVIEW ("data type is undefined")."""
    c = d.const(t)[0]
    if t in NUM: return d.node("Add", [("x", prev), ("y", c)], [("x+y", t)], lambda x, y: (conv(t, x + y),))[0]
    if t == "string": return d.node("Concatenate Strings", [("string", prev), ("string", c)], [("concatenated string", t)], lambda x, y: (x + y,))[0]
    if is_arr(t): return d.node("Build Array", [("array", prev), ("array", c)], [("appended array", t)], lambda x, y: (x + y,), ' concat="true"')[0]
    b = d.const("bool")[0]
    return d.node("Select", [("t", prev), ("s", b), ("f", c)], [("s? t:f", t)], lambda x, s, y: (x if s else y,))[0]


def call(d, c, err=None):
    """One call: random arguments, an unwired input takes the callee's own default."""
    p, r = d.p, d.p.r; args = []
    for n, t, v, need, _ in c.ins:
        try: args.append(d.pick(lambda y: feeds(y, t)) if need or r.random() < .7 else None)
        except Skip:
            if need: raise
            args.append(None)
    ins = [("%s:%s" % (esc(n), a[0] if a else "")) for (n, *_), a in zip(c.ins, args) if a or r.random() < .5]
    if err: ins.append("error in:" + err)
    r.shuffle(ins); on, outs = [], []
    for n, t, q in c.outs:
        if r.random() < .85:
            o = d.net(t); on.append((o, q)); outs.append("%s:%s" % (esc(n), o)); p.maker[o] = "SubVI <- " + p.maker.get(q, "literal")
        elif r.random() < .5: outs.append(esc(n) + ":")
    e1 = None
    if err: e1 = "%d.v" % p.new(); outs.append("error out:" + e1)
    d.xml.append('<Call target="%s.vi" inputs=%s outputs=%s uid="%d" uid_parent="%s"/>' % (c.name, quoteattr(",".join(ins)), quoteattr(",".join(outs)), p.new(), d.uid))
    p.heights[-1] = max(p.heights[-1], c.height + 1); p.used.append("SubVI")
    if any(a and a[1] != t for (_, t, *_), a in zip(c.ins, args)): p.used.append("coerced argument")

    def run(e):
        w = {q: coerced(a[1], t, e[a[0]]) if a else v for (_, t, v, _, q), a in zip(c.ins, args)}
        c.body.run(w)
        for o, q in on: e[o] = w[q]
    d.ops.append(run)
    return e1


def signature(d):
    r, t = d.p.r, []
    for _ in range(r.randint(1, 4)):
        q = d.pick(lambda q: True)[1]
        if q in NUM and r.random() < .4: q = r.choice(NUM)
        elif is_arr(q) and q[1] in NUM and r.random() < .3: q = arr(r.choice(NUM))
        t.append(q)
    return t


@op("SubVI")
def subvi(d, name):
    p, r = d.p, d.p.r
    c = [c for c in p.callees if c and not c.state]
    c = r.choice(c) if c and (r.random() < .5 or len(p.callees) > 4) else None
    if c is None:
        if p.level > 1 or len(p.callees) > 4: raise Skip()
        c = build(d, signature(d), False)
    for _ in range(r.choice([1, 1, 2, 3])): call(d, c)


@op("SubVI state")
def session(d, name):
    """Calls of one functional global in an order the error wire fixes."""
    p, r = d.p, d.p.r
    if p.level and not p.stateful_body or p.level > 1 or len(p.callees) > 4: raise Skip()
    c = build(d, signature(d), True); p.used.append(name); err = d.p.new(); u = err
    d.xml.append('<Constant _name="no error %d" type="%s" value="[false,0,]" uid="%d" uid_parent="%s" outputs="value:%d.v"/>' % (u, ERR, u, d.uid, u)); err = "%d.v" % u
    for _ in range(r.randint(2, 4)):
        if d.depth > 1 or r.random() < .6: err = call(d, c, err); continue
        u, reg, e0, e2 = p.new(), p.new(), "%d.v" % p.new(), "%d.v" % p.new(); b = Diagram(p, str(u), 2); i = b.net("int32"); n = r.randint(0, 4)
        ins = [(m, tun(b, m, k + 1), t) for k, (m, t) in enumerate(d.nets[-12:])]; b.nets += [(q, t) for _, q, t in ins]
        # a required input always finds its type: it was taken from this diagram's nets, though maybe an older one
        for k, (_, t, *_) in enumerate(c.ins):
            if not any(feeds(y, t) for _, y in b.nets): b.const(t)
        mark = len(b.nets); e1 = call(b, c, e0); outs = []
        b.xml.append('<ShiftReg uid="%d" uid_parent="%d"><Left inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/><Right inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/></ShiftReg>'
                     % (reg, u, err, e0, p.new(), reg, e1, e2, p.new(), reg))
        for m, t in b.nets[mark:]:
            mode = "index" if simple(t) and r.random() < .8 else ""
            o = d.net(arr(t) if mode else t); p.maker[o] = p.maker[m] + " in a loop"; outs.append((m, o, t, mode))
            b.xml.append('<Tunnel _id="Out%d"%s inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (len(outs), ' mode="index"' if mode else "", m, o, p.new(), u))
        maxin = d.const("int32", n)[0]
        d.xml.append('<Structure _name="For Loop" count="%s" maxin="%s" maxout="" uid="%d" uid_parent="%s">%s</Structure>' % (i, maxin, u, d.uid, "\n".join(b.xml)))

        def run(e, b=b, i=i, n=n, ins=ins, outs=outs):
            for _, o, t, mode in outs: e[o] = [] if mode else default(t)
            for k in range(n):
                w = {i: k, **{q: e[m] for m, q, _ in ins}}; b.run(w)
                for m, o, _, mode in outs: e[o] = e[o] + [w[m]] if mode else w[m]
        d.ops.append(run); err = e2


@op("Enum maths")
def enum_maths(d, name):
    a, t = d.pick(is_enum); k = len(t[2]); up = d.p.r.random() < .5
    if d.p.r.random() < .5:             # any other maths answers the plain number
        b, tb = d.pick(lambda q: q in NUM or is_enum(q)); nm = d.p.r.choice(list(ARITH)); out, f = ARITH[nm]
        u = unify(t[1], tb[1] if is_enum(tb) else tb)
        if u is None: raise Skip()
        d.node(nm, [("x", a), ("y", b)], [(out, u)], lambda x, y: (conv(u, f(conv(u, x), conv(u, y))),)); return
    d.node("Increment" if up else "Decrement", [("x", a)], [("x+1" if up else "x-1", t)], lambda x: ((x + (1 if up else -1)) % k,))


@op("Enum use")
def enum_use(d, name):
    r = d.p.r; a, t = d.pick(is_enum); how = r.choice(["int", "cmp", "cmpint", "text"])
    if how == "int": d.node("To Long Integer", [("number", a)], [("32bit integer", "int32")], lambda x: (x,))
    elif how == "text":
        d.node("Format Into String", [("format string", d.const("string", "%s|%d")[0]), ("initial string", ""), ("input 1", a), ("input 2", a)],
               [("resulting string", "string")], lambda f, x, y: ("%s|%d" % (t[2][x], y),))
    else:
        b, tb = d.pick(lambda q: q == t) if how == "cmp" else d.pick(lambda q: q == t[1] or q == "int32"); n = r.choice(list(CMP)); o, f = CMP[n]
        u = unify(t[1], tb if tb in NUM else t[1])
        d.node(n, [("x", a), ("y", b)], [(o, "bool")], lambda x, y: (f(conv(u, x), conv(u, y)),))
