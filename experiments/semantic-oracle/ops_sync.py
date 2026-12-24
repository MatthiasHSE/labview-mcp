"""Queues and notifiers: a session is ordered by its error wire, so every value is determined."""
import generate
from generate import *
from xml.sax.saxutils import quoteattr

generate.PARTS += ["Enqueue Element", "Enqueue Element At Opposite End", "Lossy Enqueue Element", "Dequeue Element", "Preview Queue Element",
                   "Flush Queue", "Get Queue Status", "produce", "consume", "Send Notification", "Wait on Notification", "Get Notifier Status",
                   "Cancel Notification"]
simple = lambda t: not is_arr(t) and not is_a2(t)
NOERR = "error in (no error)"


@op("Queue")
def queue(d, name):
    r = d.p.r; sample, t = d.pick(lambda q: True); cap = r.choice([None, None, 1, 2, 3])
    capn = d.const("int32", cap)[0] if cap else None
    zero_ms = d.const("int32", 0)[0]
    ins = [("element data type", sample)] + ([("max queue size (-1, unlimited)", capn)] if cap else [])
    q, new, err = raw(d, "Obtain Queue", ins, [("queue out", None, "wire"), ("created new?", "bool", "show"), ("error out", None, "wire")],
                      lambda *_: ({"c": cap, "q": []}, True, 0))
    feeds = lambda y: y == t or (t in NUM and y in NUM)

    def put(at, y):        # y is bound here: read at run time it was the LAST operation's type
        def f(Q, v, *_):
            if y != t: v = conv(t, v)
            if Q["c"] and len(Q["q"]) >= Q["c"]: return Q, True, 0
            Q["q"].insert(0 if at else len(Q["q"]), v); return Q, False, 0
        return f

    def lossy(y):
        def f(Q, v, *_):
            if y != t: v = conv(t, v)
            out, over = default(t), False
            if Q["c"] and len(Q["q"]) >= Q["c"]: out, over = Q["q"].pop(0), True
            Q["q"].append(v); return Q, over, out, 0
        return f

    def take(pop):
        def f(Q, *_):
            if not Q["q"]: return Q, default(t), True, 0
            return Q, (Q["q"].pop(0) if pop else Q["q"][0]), False, 0
        return f
    for _ in range(r.randint(2, 7)):
        k = r.choice(["Enqueue Element"] * 3 + ["Enqueue Element At Opposite End", "Lossy Enqueue Element", "Dequeue Element", "Dequeue Element",
                      "Preview Queue Element", "Flush Queue", "Get Queue Status", "produce", "consume"])
        if d.p.sync and k not in d.p.sync: k = r.choice(d.p.sync)
        E, X = [(NOERR, err)], ("error out", None, "wire")
        if k.startswith("Enqueue"):
            v, y = d.pick(feeds)
            q, _, err = raw(d, k, [("queue", q), ("element", v), ("timeout in ms (-1)", zero_ms)] + E,
                            [("queue out", None, "wire"), ("timed out?", "bool", "show"), X], put(k.endswith("End"), y))
        elif k[0] == "L":
            v, y = d.pick(feeds)
            q, _, _, err = raw(d, k, [("queue", q), ("element", v)] + E,
                               [("queue out", None, "wire"), ("overflow?", "bool", "show"), ("overflow element", t, "show"), X], lossy(y))
        elif k[:3] in ("Deq", "Pre"):
            q, _, _, err = raw(d, k, [("queue", q), ("timeout in ms (-1)", zero_ms)] + E,
                               [("queue out", None, "wire"), ("element", t, "show"), ("timed out?", "bool", "show"), X], take(k[0] == "D"))
        elif k[0] == "F":
            def flush(Q, *_):
                v = list(Q["q"]); Q["q"].clear(); return Q, v, 0
            q, _, err = raw(d, k, [("queue", q)] + E, [("queue out", None, "wire"), ("remaining elements", arr(t), "show" if simple(t) else ""), X], flush)
        elif k[0] == "G":
            yes = d.const("bool", True)[0]
            outs = [("max queue size", "int32", "show"), ("elements", arr(t), "show" if simple(t) else ""), ("# elements in queue", "int32", "show"), ("queue out", None, "wire"), X]
            q, err = raw(d, k, [("queue", q), ("return elements? (F)", yes)] + E, outs,
                         lambda Q, *_: (Q["c"] or -1, list(Q["q"]), len(Q["q"]), Q, 0))[3:]
        else:
            u = d.p.new(); b = Diagram(d.p, str(u), d.depth + 1); i = "%d.v" % d.p.new(); e0, e1, e2, reg = ("%d.v" % d.p.new(), None, "%d.v" % d.p.new(), d.p.new())
            if k == "produce":
                src, _ = d.pick(lambda y: is_arr(y) and y[1] == t); y = t; maxin = ""
            else: maxin = d.const("int32", r.randint(0, 4))[0]
            qi = tun(b, q, 1); zi = tun(b, zero_ms, 2)
            if k == "produce":
                v = tun(b, src, 3, "index")
                e1 = raw(b, "Enqueue Element", [("queue", qi), ("element", v), ("timeout in ms (-1)", zi), (NOERR, e0)],
                         [("queue out", None, ""), ("timed out?", "bool", "show"), X], put(False, t))[2]
                seen = b.nets[-1:]
            else:
                e1 = raw(b, "Dequeue Element", [("queue", qi), ("timeout in ms (-1)", zi), (NOERR, e0)],
                         [("queue out", None, ""), ("element", t, "show"), ("timed out?", "bool", "show"), X], take(True))[3]
                seen = b.nets[-2:]
            b.xml.append('<ShiftReg uid="%d" uid_parent="%d"><Left inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/><Right inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/></ShiftReg>'
                         % (reg, u, err, e0, d.p.new(), reg, e1, e2, d.p.new(), reg))
            outs = []
            for n, nt in seen:
                if not simple(nt): continue
                o = d.net(arr(nt)); d.p.maker[o] = k + " loop"; outs.append((n, o))
                b.xml.append('<Tunnel _id="Out%d" mode="index" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (len(outs), n, o, d.p.new(), u))
            d.xml.append('<Structure _name="For Loop" count="%s" maxin="%s" maxout="" uid="%d" uid_parent="%s">%s</Structure>' % (i, maxin, u, d.uid, "\n".join(b.xml)))

            def run(e, b=b, maxin=maxin, src=src if k == "produce" else None, vi=v if k == "produce" else None, outs=outs, q=q, qi=qi, zi=zi, e0=e0, e2=e2):
                res = [[] for _ in outs]
                for j in range(e[maxin] if maxin else len(e[src])):
                    w = {qi: e[q], zi: 0, e0: 0}
                    if vi: w[vi] = e[src][j]
                    b.run(w)
                    for x, (n, _) in zip(res, outs): x.append(w[n])
                for x, (_, o) in zip(res, outs): e[o] = x
                e[e2] = 0
            d.ops.append(run); err = e2
    raw(d, "Release Queue", [("queue", q), (NOERR, err)], [("queue name", "string", ""), ("remaining elements", arr(t), "show" if simple(t) else ""), ("error out", None, "")],
        lambda Q, *_: ("", list(Q["q"]), 0))


@op("Notifier")
def notifier(d, name):
    r = d.p.r; sample, t = d.pick(lambda q: True); ms = d.const("int32", 0)[0]; X = ("error out", None, "wire")
    q, _, err = raw(d, "Obtain Notifier", [("notification data type", sample)], [("notifier out", None, "wire"), ("created new?", "bool", "show"), X], lambda *_: ({"v": None}, True, 0))
    feeds = lambda y: y == t or (t in NUM and y in NUM)
    for _ in range(r.randint(2, 6)):
        k = r.choice(["Send Notification"] * 2 + ["Wait on Notification"] * 2 + ["Get Notifier Status", "Cancel Notification"])
        if d.p.sync and k not in d.p.sync: k = r.choice(d.p.sync)
        E = [("notifier", q)]; O = ("notifier out", None, "wire")
        last = lambda N: default(t) if N["v"] is None else N["v"]
        if k[0] == "S":
            v, y = d.pick(feeds)

            def send(N, v, *_, y=y): N["v"] = v if y == t else conv(t, v); return N, 0
            q, err = raw(d, k, E + [("notification", v), (NOERR, err)], [O, X], send)
        elif k[0] == "W":
            q, _, _, err = raw(d, k, E + [("timeout in ms (-1)", ms), (NOERR, err)], [O, ("notification", t, "show"), ("timed out?", "bool", "show"), X],
                               lambda N, *_: (N, last(N), N["v"] is None, 0))
        elif k[0] == "G":
            q, _, _, err = raw(d, k, E + [(NOERR, err)], [O, ("current notification", t, "show"), ("# waiting", "int32", "show"), X], lambda N, *_: (N, last(N), 0, 0))
        else:
            def cancel(N, *_):
                v = last(N); N["v"] = None; return N, v, 0
            q, _, err = raw(d, k, E + [(NOERR, err)], [O, ("canceled notifcation", t, "show"), X], cancel)
    raw(d, "Release Notifier", [("notifier", q), (NOERR, err)], [("notifier name", "string", ""), ("last notification", t, "show"), ("error out", None, "")], lambda N, *_: ("", last(N), 0))
