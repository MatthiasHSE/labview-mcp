"""User events: fired in a known order, handled by a loop that stops on Timeout, with a trace."""
from generate import *
from xml.sax.saxutils import quoteattr

NOERR = "error in (no error)"


@op("User Events")
def events(d, name):
    if d.depth: raise Skip()
    r, p = d.p.r, d.p; X = ("error out", None, "wire"); evs = []; err = None; tag = p.new()
    for k in range(r.randint(1, 3)):
        t = d.pick(lambda q: q[0] == "obj" or "'obj'" not in repr(q))[1]; nm = "Ev%d%s" % (tag, "ABC"[k]); v = default(t); n, u = "%d.v" % p.new(), p.new()
        d.xml.append('<Constant _name="%s" type=%s uid="%d" uid_parent="%s" value=%s outputs="value:%s"%s/>' % (nm, quoteattr(spell(t)), u, d.uid, quoteattr(lit(t, v)), n, p.decor(t, v) if t[0] == "obj" else ""))
        d.ops.append(lambda e, n=n: e.__setitem__(n, 0))
        ref, err = raw(d, "Create User Event", [("user event datatype", n)] + ([("error in", err)] if err else []), [("user event", None, "wire"), X], lambda *_, k=k: (k, 0))
        evs.append((nm, t, ref))
    order = r.sample(range(len(evs)), len(evs)); log = []
    reg, err = raw(d, "Register For Events", [(NOERR, err)] + [("event source", evs[k][2]) for k in order], [("event registration refnum", None, "wire"), X], lambda *_: (0, 0))
    d.ops.append(lambda e: log.clear())
    for _ in range(r.randint(1, 6)):
        k = r.randrange(len(evs)); v = d.pick(lambda q: q == evs[k][1])[0]
        err = raw(d, "Generate User Event", [("user event", evs[k][2]), ("event data cluster", v), ("error in", err)], [("user event out", None, ""), X],
                  lambda _, v, *__, k=k: (log.append((k, v)), 0))[1]
    u = p.new(); b = Diagram(p, str(u), 1); i = "%d.v" % p.new(); ms = d.const("int32", 60)[0]
    # the refnum tunnel waits for the last Generate: the loop takes the error wire too
    ri, mi, _ = tun(b, reg, 1), tun(b, ms, 2), tun(b, err, 3)
    regs = []
    for _ in range(r.randint(1, 3)):
        s, t = d.pick(lambda q: True); regs.append((s, t, "%d.v" % p.new(), p.new(), p.new(), p.new()))
    es = p.new(); xs = ['<Tunnel _id="In1" inputs="value:%s" uid="%d" uid_parent="%d"/>' % (ri, p.new(), es)]
    xs += ['<Tunnel _id="In%d" inputs="value:%s" uid="%d" uid_parent="%d"/>' % (j + 2, x[2], p.new(), es) for j, x in enumerate(regs)]
    unw = r.random() < .3; frames = {}
    for k in r.sample(range(len(evs)), len(evs)) + [-1]:
        f = p.new(); fb = Diagram(p, str(f), 2); inner = []; pay = []
        fb.xml.append('<Tunnel _id="In1" outputs="value:" uid="%d" uid_parent="%d"/>' % (p.new(), f))
        for j, x in enumerate(regs):
            n = fb.net(x[1]); inner.append(n); fb.xml.append('<Tunnel _id="In%d" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (j + 2, n, p.new(), f))
        if k >= 0:
            nm, t, _ = evs[k]
            pay = [(fn, fb.net(ft)) for fn, ft in t[1]] if is_clu(t) else [(nm, fb.net(t))]
            fb.xml.append('<Node _name="Event Data Node" fields="Source,%s,Time" outputs="Source:,%s,Time:" uid="%d" uid_parent="%d"/>' % (
                ",".join(a for a, _ in pay), ",".join("%s:%s" % x for x in pay), p.new(), f))
        fill(fb, r.randint(0, 4))
        outs = [fb.pick(lambda q: q == x[1])[0] for x in regs]
        which = fb.const("int32", k)[0]; stop = fb.const("bool", k < 0)[0]
        w = "" if unw and k >= 0 else which
        for j, n in enumerate(outs + [w, stop]): fb.xml.append('<Tunnel _id="Out%d" inputs="value:%s" uid="%d" uid_parent="%d"/>' % (j + 1, n, p.new(), f))
        frames[k] = (fb, inner, [n for _, n in pay], outs, w)
        sel = " Timeout " if k < 0 else " <%s>\\3A User Event " % evs[k][0]
        xs.append('<CaseFrame selector=%s uid="%d" uid_parent="%d">%s</CaseFrame>' % (quoteattr(sel), f, es, "\n".join(fb.xml)))
    on = ["%d.v" % p.new() for _ in range(len(regs) + 2)]
    for j, n in enumerate(on): xs.append('<Tunnel _id="Out%d"%s outputs="value:%s" uid="%d" uid_parent="%d"/>' % (j + 1, ' cond="true"' if unw and j == len(regs) else "", n, p.new(), es))
    b.xml.append('<Structure _name="Event Structure" timeoutin="%s" uid="%d" uid_parent="%d">%s</Structure>' % (mi, es, u, "\n".join(xs)))
    b.xml.append('<Condition inputs="value:%s" uid="%d" uid_parent="%d" value="stop"/>' % (on[-1], p.new(), u))
    fin = []
    for (s, t, inn, a, bb, c), n in zip(regs, on):
        o = d.net(t); fin.append(o); p.maker[o] = "event loop shift register"
        b.xml.append('<ShiftReg uid="%d" uid_parent="%d"><Left inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/><Right inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/></ShiftReg>' % (a, u, s, inn, bb, a, n, o, c, a))
    tr = d.net(arr("int32")); p.maker[tr] = "event trace"
    b.xml.append('<Tunnel _id="Out1" mode="index" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (on[-2], tr, p.new(), u))
    done = "%d.v" % p.new(); b.xml.append('<Tunnel _id="Out2" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (ri, done, p.new(), u))
    d.xml.append('<Structure _name="While Loop" count="%s" uid="%d" uid_parent="%s">%s</Structure>' % (i, u, d.uid, "\n".join(b.xml)))

    def run(e):
        st = [e[x[0]] for x in regs]; trace = []
        for k, v in log + [(-1, None)]:
            fb, inner, pay, outs, w = frames[k]; q = dict(zip(inner, st))
            if k >= 0: q.update(zip(pay, v if is_clu(evs[k][1]) else [v]))
            fb.run(q); st = [q[n] for n in outs]; trace.append(k if w else 0)
        e.update(zip(fin, st)); e[tr] = trace; e[done] = 0
    d.ops.append(run)
    err = raw(d, "Unregister For Events", [("event registration refnum", done)], [X], lambda *_: (0,))[0]
    for _, _, ref in evs: err = raw(d, "Destroy User Event", [("user event", ref), ("error in", err)], [X], lambda *_: (0,))[0]
