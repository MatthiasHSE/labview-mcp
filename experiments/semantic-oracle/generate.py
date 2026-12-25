"""Random, typed AIXML programs together with the values LabVIEW must compute for them.

    generate.py <out dir> --count 100 --seed 1 [--nodes 25] [--only 'Name|Name' | --each]

Every net on the top-level diagram gets its own indicator, so a difference names the node that
made it. The model is written from LabVIEW's documented semantics and shares no code with the
composer. Writes <n>.xml and expected.json.
"""
import argparse, json, math, os, random, struct
from xml.sax.saxutils import quoteattr

INTS = {"int8": (8, 1), "int16": (16, 1), "int32": (32, 1), "int64": (64, 1),
        "uint8": (8, 0), "uint16": (16, 0), "uint32": (32, 0), "uint64": (64, 0)}
NUM = list(INTS) + ["double", "single"]


def f32(x):
    try:
        return struct.unpack("<f", struct.pack("<f", x))[0]
    except OverflowError:
        return math.copysign(math.inf, x)


def wrap(t, v):
    bits, signed = INTS[t]
    v &= (1 << bits) - 1
    return v - (1 << bits) if signed and v >> (bits - 1) else v


def conv(t, v):
    """A value coerced to scalar type t: int to int wraps, float to int rounds to even and clips."""
    if t == "double": return float(v)
    if t == "single": return f32(float(v))
    if isinstance(v, float):
        if v != v: raise Skip()   # NaN to integer is not modelled
        bits, signed = INTS[t]
        lo, hi = (-(1 << bits - 1), (1 << bits - 1) - 1) if signed else (0, (1 << bits) - 1)
        return max(lo, min(hi, round(v)))
    return wrap(t, v)


def unify(a, b):
    if a == b: return a
    if "double" in (a, b): return "double"
    if "single" in (a, b):
        o = b if a == "single" else a
        return "single" if INTS[o][0] <= 16 else None
    (ba, sa), (bb, sb) = INTS[a], INTS[b]
    if ba != bb: return a if ba > bb else b
    return a if not sa else b


is_arr = lambda t: isinstance(t, tuple) and t[0] == "arr"
is_clu = lambda t: isinstance(t, tuple) and t[0] == "clu"
named = lambda t: is_clu(t) and t[1][0][0] == "A"      # Bundle takes its field names off the wires
arr = lambda t: ("arr", t)
is_a2 = lambda t: isinstance(t, tuple) and t[0] == "a2"
arr2 = lambda t: ("a2", t)
is_enum = lambda t: isinstance(t, tuple) and t[0] == "enum"      # ("enum", base, items); the value is the index


def default(t):
    if is_arr(t) or is_a2(t): return []
    if is_clu(t): return tuple(default(x) for _, x in t[1])
    return {"bool": False, "string": ""}.get(t, 0.0 if t in ("double", "single") else 0)


def spell(t):
    if is_arr(t): return "array{%s}" % spell(t[1])
    if is_a2(t): return "array.2{%s}" % spell(t[1])
    if is_clu(t): return "cluster{%s}" % ",".join("%s.%s" % (spell(x), n) for n, x in t[1])
    if is_enum(t) and len(t) == 2: return "uint16{%s}" % ",".join(t[1])      # ops_refs: never in Diagram.nets
    if is_enum(t): return "%s{%s}" % (t[1], ",".join(map(esc, t[2])))
    return t


def lit(t, v):
    if is_a2(t): return "[%s]" % ",".join(lit(arr(t[1]), x) for x in v)
    if v == [""]: return '[""]'
    if is_arr(t): return "[%s]" % ",".join(lit(t[1], x) for x in v)
    if is_clu(t): return "[%s]" % ",".join(lit(x, y) for (_, x), y in zip(t[1], v))
    if t == "bool": return "true" if v else "false"
    if t in ("double", "single"): return repr(v)
    return str(v)


esc = lambda s: s.replace(",", "\\2C").replace(":", "\\3A")


class Diagram:
    def __init__(self, prog, uid, depth):
        self.p, self.uid, self.depth = prog, uid, depth
        self.nets, self.ops, self.xml = [], [], []

    def net(self, t):
        n = "%d.v" % self.p.new()
        self.nets.append((n, t))
        self.p.types[n] = spell(t)
        return n

    def pick(self, pred, r=None):
        c = [x for x in self.nets if pred(x[1])]
        if not c: raise Skip()
        k = self.p.r.random()
        return c[-1 - int(len(c) * k * k)] if len(c) > 1 else c[0]

    def const(self, t, v=None, control=False):
        v = self.p.value(t) if v is None else v
        n, u = self.net(t), self.p.new()
        tag = "Control" if control else "Constant"
        self.xml.append('<%s _name="k%d" type=%s uid="%d" uid_parent="%s" value=%s outputs="value:%s"%s/>'
                        % (tag, u, quoteattr(spell(t)), u, self.uid, quoteattr(lit(t, v)), n, self.p.decor(t, v)))
        self.ops.append(lambda e, n=n, v=v: e.__setitem__(n, v))
        return n, t

    def node(self, name, ins, outs, fn, attrs=""):
        """ins [(terminal, net)], outs [(terminal, type)]; fn(*values) -> tuple of outputs."""
        u = self.p.new()
        self.p.used.append(name)
        on = [self.net(t) for _, t in outs]
        for n in on: self.p.maker[n] = name
        self.xml.append("<Node _name=%s%s inputs=%s outputs=%s uid=\"%d\" uid_parent=\"%s\"/>" % (
            quoteattr(name), attrs, quoteattr(",".join("%s:%s" % (esc(a), n) for a, n in ins)),
            quoteattr(",".join("%s:%s" % (esc(a), n) for (a, _), n in zip(outs, on))), u, self.uid))
        src = [n for _, n in ins if n]

        def run(e):
            for n, v in zip(on, fn(*[e[s] for s in src])): e[n] = v
        self.ops.append(run)
        return on

    def run(self, env):
        for op in self.ops: op(env)
        return env


class Skip(Exception):
    pass


def scalar_of(t): return t[1] if is_arr(t) else t


def lift(f, ta, tb, a, b):
    if is_arr(ta) and is_arr(tb): return [f(x, y) for x, y in zip(a, b)]
    if is_arr(ta): return [f(x, b) for x in a]
    if is_arr(tb): return [f(a, y) for y in b]
    return f(a, b)


numeric = lambda t: scalar_of(t) in NUM
integer = lambda t: scalar_of(t) in INTS
anyint = lambda t: t in INTS

OPS = {}


def op(*names):
    def deco(f):
        for n in names: OPS[n] = f
        return f
    return deco


def two(d, pred):
    a, b = d.pick(pred), d.pick(pred)
    u = unify(scalar_of(a[1]), scalar_of(b[1]))
    if u is None: raise Skip()
    return a, b, u


ARITH = {"Add": ("x+y", lambda x, y: x + y), "Subtract": ("x-y", lambda x, y: x - y),
         "Multiply": ("x*y", lambda x, y: x * y)}


@op(*ARITH)
def arith(d, name):
    out, f = ARITH[name]
    (a, ta), (b, tb), u = two(d, numeric)
    t = arr(u) if is_arr(ta) or is_arr(tb) else u
    d.node(name, [("x", a), ("y", b)], [(out, t)],
           lambda x, y: (lift(lambda p, q: conv(u, f(conv(u, p), conv(u, q))), ta, tb, x, y),))


@op("Divide")
def divide(d, name):
    (a, ta), (b, tb), u = two(d, numeric)
    if u in INTS: u = "double"
    t = arr(u) if is_arr(ta) or is_arr(tb) else u

    def f(p, q):
        p, q = conv(u, p), conv(u, q)
        if q == 0 or math.isnan(q) or math.isnan(p):
            r = math.nan if p == 0 or p != p or q != q else math.copysign(math.inf, p) * math.copysign(1, q)
        else: r = p / q if not (math.isinf(p) and math.isinf(q)) else math.nan
        return conv(u, r)
    d.node(name, [("x", a), ("y", b)], [("x/y", t)], lambda x, y: (lift(f, ta, tb, x, y),))


@op("Quotient & Remainder")
def qr(d, name):
    a, ta = d.pick(anyint)
    b, tb = d.const(ta, d.p.r.choice([1, 2, 3, 7, 10]))
    d.node(name, [("x", a), ("y", b)], [("x-y*floor(x/y)", ta), ("floor(x/y)", ta)],
           lambda x, y: (x - y * (x // y), x // y))


UN = {"Increment": ("x", "x+1", lambda x: x + 1), "Decrement": ("x", "x-1", lambda x: x - 1),
      "Negate": ("x", "-x", lambda x: -x), "Absolute Value": ("x", "abs(x)", abs),
      "Square": ("x", "x^2", lambda x: x * x)}


@op(*UN)
def unary(d, name):
    i, o, f = UN[name]
    a, ta = d.pick(lambda t: numeric(t) and not (name[0] in "NA" and scalar_of(t)[0] == "u")); u = scalar_of(ta)
    d.node(name, [(i, a)], [(o, ta)],
           lambda x: ([conv(u, f(v)) for v in x] if is_arr(ta) else conv(u, f(x)),))


CMP = {"Greater?": ("x > y?", lambda x, y: x > y), "Less?": ("x < y?", lambda x, y: x < y),
       "Equal?": ("x = y?", lambda x, y: x == y), "Not Equal?": ("x != y?", lambda x, y: x != y),
       "Greater Or Equal?": ("x >= y?", lambda x, y: x >= y),
       "Less Or Equal?": ("x <= y?", lambda x, y: x <= y)}


@op(*CMP)
def compare(d, name):
    o, f = CMP[name]
    if d.p.r.random() < .25:
        a, b = d.pick(lambda t: t == "string"), d.pick(lambda t: t == "string")
        d.node(name, [("x", a[0]), ("y", b[0])], [(o, "bool")], lambda x, y: (f(x, y),))
        return
    (a, ta), (b, tb), u = two(d, numeric)
    t = arr("bool") if is_arr(ta) or is_arr(tb) else "bool"
    d.node(name, [("x", a), ("y", b)], [(o, t)],
           lambda x, y: (lift(lambda p, q: f(conv(u, p), conv(u, q)), ta, tb, x, y),))


ZERO = {"Equal To 0?": ("x = 0?", lambda x: x == 0), "Greater Than 0?": ("x > 0?", lambda x: x > 0),
        "Less Than 0?": ("x < 0?", lambda x: x < 0)}


@op(*ZERO)
def zero(d, name):
    o, f = ZERO[name]
    a, ta = d.pick(lambda t: t in NUM)
    d.node(name, [("x", a)], [(o, "bool")], lambda x: (f(x),))


LOG = {"And": ("x .and. y?", lambda x, y: x & y), "Or": ("x .or. y?", lambda x, y: x | y),
       "Exclusive Or": ("x .xor. y?", lambda x, y: x ^ y)}


@op(*LOG)
def logic(d, name):
    o, f = LOG[name]
    if d.p.r.random() < .5:
        a, b = d.pick(lambda t: scalar_of(t) == "bool"), d.pick(lambda t: scalar_of(t) == "bool")
        u = "bool"; c = lambda v: v
    else:
        a, b, u = two(d, integer); c = lambda v: conv(u, v)
    t = arr(u) if is_arr(a[1]) or is_arr(b[1]) else u
    d.node(name, [("x", a[0]), ("y", b[0])], [(o, t)],
           lambda x, y: (lift(lambda p, q: c(f(c(p), c(q))), a[1], b[1], x, y),))


@op("Not")
def not_(d, name):
    a, ta = d.pick(lambda t: scalar_of(t) == "bool" or t in INTS)
    g = (lambda v: not v) if scalar_of(ta) == "bool" else (lambda v: wrap(ta, ~v))
    d.node(name, [("x", a)], [(".not. x?", ta)], lambda x: ([g(v) for v in x] if is_arr(ta) else g(x),))


@op("Select")
def select(d, name):
    s = d.pick(lambda t: t == "bool")
    t = d.pick(lambda t: True)
    if t[1] in NUM:
        f = d.pick(lambda q: q in NUM); u = unify(t[1], f[1])
        if u is None: raise Skip()
        g = lambda v: conv(u, v)
    else:
        f = d.pick(lambda q: q == t[1]); u = t[1]; g = lambda v: v
    d.node(name, [("t", t[0]), ("s", s[0]), ("f", f[0])], [("s? t:f", u)], lambda a, c, b: (g(a if c else b),))


@op("Max & Min")
def maxmin(d, name):
    a, b, u = two(d, lambda t: t in NUM)
    d.node(name, [("x", a[0]), ("y", b[0])], [("max(x,y)", u), ("min(x,y)", u)],
           lambda x, y: (max(conv(u, x), conv(u, y)), min(conv(u, x), conv(u, y))))


CONVERT = {"To Byte Integer": ("8bit integer", "int8"), "To Word Integer": ("16bit integer", "int16"),
           "To Long Integer": ("32bit integer", "int32"), "To Unsigned Byte Integer": ("unsigned 8bit integer", "uint8"),
           "To Double Precision Float": ("double precision float", "double")}


@op(*CONVERT)
def convert(d, name):
    o, t = CONVERT[name]
    a, ta = d.pick(numeric)
    d.node(name, [("number", a)], [(o, arr(t) if is_arr(ta) else t)],
           lambda x: ([conv(t, v) for v in x] if is_arr(ta) else conv(t, x),))


@op("Boolean To (0,1)")
def b01(d, name):
    a, ta = d.pick(lambda t: scalar_of(t) == "bool")
    d.node(name, [("Boolean", a)], [("0, 1", arr("int16") if is_arr(ta) else "int16")],
           lambda x: ([int(v) for v in x] if is_arr(ta) else int(x),))


@op("Compound Arithmetic")
def compound(d, name):
    o = d.p.r.choice(["Add", "Multiply", "AND", "OR", "XOR"])
    n = d.p.r.randint(2, 5)
    if o in ("Add", "Multiply"):
        a = [d.pick(lambda t: t in ("double", "int32", "int16", "uint8")) for _ in range(n)]
    else:
        a = [d.pick(lambda t: t == "bool") for _ in range(n)]
    u = a[0][1]
    for x in a: u = unify(u, x[1]) if u in NUM else u
    inv = [d.p.r.random() < .3 for _ in range(n + 1)]
    if o == "Multiply": inv = [False] * (n + 1)

    def f(*v):
        v = [conv(u, x) if u in NUM else x for x in v]
        if o == "Add": r = sum((-x if i else x) for x, i in zip(v, inv[1:])); r = -r if inv[0] else r
        elif o == "Multiply": r = math.prod(v)
        else:
            v = [x != i for x, i in zip(v, inv[1:])]
            r = all(v) if o == "AND" else any(v) if o == "OR" else sum(v) % 2 == 1
            r = r != inv[0]
        return (conv(u, r) if u in NUM else r,)
    at = ' operation="%s"' % o + (' inversions="%s"' % ",".join("i" if i else " " for i in inv) if any(inv) else "")
    d.node(name, [("value", x[0]) for x in a], [("result", u)], f, at)


# --- arrays -------------------------------------------------------------------------------------
def idx(d, size=6): return d.const("int32", d.p.r.randint(0, size))


@op("Array Size")
def asize(d, name):
    a, _ = d.pick(is_arr)
    d.node(name, [("array", a)], [("size(s)", "int32")], lambda x: (len(x),))


@op("Index Array")
def index(d, name):
    a, t = d.pick(is_arr); n = d.p.r.randint(1, 3)
    first = idx(d)[0]
    g = lambda x, i: x[i] if 0 <= i < len(x) else default(t[1])
    d.node(name, [("array", a), ("index", first)] + [("index", "")] * (n - 1), [("element", t[1])] * n,
           lambda x, i: tuple(g(x, i + k) for k in range(n)))


@op("Build Array")
def build(d, name):
    a, t = d.pick(lambda t: not is_arr(t) and not is_a2(t))
    if d.p.r.random() < .5:
        n = [a] + [d.pick(lambda q: q == t)[0] for _ in range(d.p.r.randint(0, 3))]
        d.node(name, [("element", x) for x in n], [("appended array", arr(t))], lambda *v: (list(v),))
    else:
        parts = [d.pick(lambda q: q == t or q == arr(t)) for _ in range(d.p.r.randint(1, 3))] + [d.pick(lambda q: q == arr(t))]
        d.p.r.shuffle(parts)

        def f(*v):
            r = []
            for (_, q), x in zip(parts, v): r += x if q == arr(t) else [x]
            return (r,)
        d.node(name, [("array" if q == arr(t) else "element", x) for x, q in parts], [("appended array", arr(t))], f, ' concat="true"')


@op("Array Subset")
def subset(d, name):
    a, t = d.pick(is_arr); i = idx(d)[0]
    if d.p.r.random() < .5:
        d.node(name, [("array", a), ("index", i), ("length", "")], [("subarray", t)], lambda x, i: (x[i:],))
    else:
        d.node(name, [("array", a), ("index", i), ("length", idx(d)[0])], [("subarray", t)], lambda x, i, n: (x[i:i + n],))


@op("Replace Array Subset")
def replace(d, name):
    a, t = d.pick(is_arr); e = d.pick(lambda q: q == t[1])[0]
    d.node(name, [("array", a), ("index", idx(d)[0]), ("new element/subarray", e)], [("output array", t)],
           lambda x, i, v: (x[:i] + [v] + x[i + 1:] if i < len(x) else x,))


@op("Insert Into Array")
def insert(d, name):
    a, t = d.pick(is_arr); e, te = d.pick(lambda q: q in (t[1], t))
    w = (lambda v: v) if te == t else (lambda v: [v])
    d.node(name, [("array", a), ("index", idx(d)[0]), ("new element/subarray", e)], [("output array", t)],
           lambda x, i, v: (x[:i] + w(v) + x[i:] if i <= len(x) else x,))


@op("Delete From Array")
def delete(d, name):
    a, t = d.pick(is_arr); i, n = idx(d)[0], idx(d, 3)[0]
    d.node(name, [("array", a), ("length", n), ("index", i)], [("array w/ subset deleted", t), ("deleted portion", t)],
           lambda x, n, i: (x[:i] + x[i + n:], x[i:i + n]))


@op("Initialize Array")
def init(d, name):
    e, t = d.pick(lambda q: not is_arr(q) and not is_a2(q))
    d.node(name, [("element", e), ("dimension size", idx(d)[0])], [("initialized array", arr(t))], lambda v, n: ([v] * n,))


@op("Reverse 1D Array")
def rev(d, name):
    a, t = d.pick(is_arr)
    d.node(name, [("array", a)], [("reversed array", t)], lambda x: (x[::-1],))


@op("Rotate 1D Array")
def rot(d, name):
    a, t = d.pick(is_arr); n = d.const("int32", d.p.r.randint(-7, 7))[0]
    d.node(name, [("n", n), ("array", a)], [("array (last n elements first)", t)],
           lambda n, x: (x[-(n % len(x)):] + x[:-(n % len(x))] if x and n % len(x) else x,))


@op("Sort 1D Array")
def sort(d, name):
    a, t = d.pick(lambda t: is_arr(t) and t[1] in list(INTS) + ["string"])
    d.node(name, [("array", a)], [("sorted array", t)], lambda x: (sorted(x),))


@op("Search 1D Array")
def search(d, name):
    a, t = d.pick(is_arr); e = d.pick(lambda q: q == t[1])[0]; s = idx(d, 2)[0]
    d.node(name, [("1D array", a), ("element", e), ("start index (0)", s)], [("index of element", "int32")],
           lambda x, v, s: (next((i for i in range(s, len(x)) if x[i] == v), -1),))


@op("Split 1D Array")
def split(d, name):
    a, t = d.pick(is_arr)
    d.node(name, [("array", a), ("index", idx(d)[0])], [("first subarray", t), ("second subarray", t)], lambda x, i: (x[:i], x[i:]))


@op("Add Array Elements")
def addall(d, name):
    a, t = d.pick(lambda t: is_arr(t) and t[1] in INTS)
    d.node(name, [("numeric array", a)], [("sum", t[1])], lambda x: (wrap(t[1], sum(x)),))


@op("And Array Elements", "Or Array Elements")
def allany(d, name):
    a, _ = d.pick(lambda t: t == arr("bool"))
    d.node(name, [("Boolean array", a)], [("logical AND" if name[0] == "A" else "logical OR", "bool")], lambda x: (all(x) if name[0] == "A" else any(x),))


@op("Decimate 1D Array")
def decimate(d, name):
    a, t = d.pick(is_arr)
    d.node(name, [("array", a)], [("elements at index 0", t), ("elements at index 1", t)],
           lambda x: (x[:len(x) // 2 * 2:2], x[1:len(x) // 2 * 2:2]))


@op("Interleave 1D Arrays")
def interleave(d, name):
    a, t = d.pick(is_arr); b = d.pick(lambda q: q == t)[0]
    d.node(name, [("array", a), ("array", b)], [("interleaved array", t)], lambda x, y: ([v for p in zip(x, y) for v in p],))


# --- strings ------------------------------------------------------------------------------------
isstr = lambda t: t == "string"


@op("String Length")
def slen(d, name):
    d.node(name, [("string", d.pick(isstr)[0])], [("length", "int32")], lambda s: (len(s),))


@op("Concatenate Strings")
def concat(d, name):
    p = [d.pick(lambda t: t in ("string", arr("string"))) for _ in range(d.p.r.randint(1, 4))]
    d.node(name, [("string", n) for n, _ in p], [("concatenated string", "string")],
           lambda *v: ("".join("".join(x) if isinstance(x, list) else x for x in v),))


@op("String Subset")
def ssub(d, name):
    d.node(name, [("string", d.pick(isstr)[0]), ("offset (0)", idx(d)[0]), ("length (rest)", idx(d)[0])], [("substring", "string")],
           lambda s, o, n: (s[o:o + n],))


@op("Reverse String", "To Upper Case", "To Lower Case")
def smap(d, name):
    o, f = {"R": ("reversed", lambda s: s[::-1])}.get(name[0], ("all upper case string", str.upper) if "Upper" in name else ("all lower case string", str.lower))
    d.node(name, [("string", d.pick(isstr)[0])], [(o, "string")], lambda s: (f(s) if s.isascii() or name[0] == "R" else skip(),))      # Python maps the micro sign out of Latin-1


@op("Number To Decimal String")
def n2s(d, name):
    d.node(name, [("number", d.pick(anyint)[0])], [("decimal integer string", "string")], lambda v: (str(v),))


# --- clusters -----------------------------------------------------------------------------------
@op("Bundle By Name")
def bbn(d, name):
    c, t = d.pick(named); k = d.p.r.sample(range(len(t[1])), d.p.r.randint(1, len(t[1])))
    src = [d.pick(lambda q, i=i: q == t[1][i][1])[0] for i in k]

    def f(*v):
        r = list(v[-1])
        for i, x in zip(k, v): r[i] = x
        return (tuple(r),)
    d.node(name, [(t[1][i][0], s) for i, s in zip(k, src)] + [("input cluster", c)], [("output cluster", t)], f,
           ' fields="%s"' % ",".join(t[1][i][0] for i in k))


@op("Unbundle By Name")
def ubn(d, name):
    c, t = d.pick(named); k = d.p.r.sample(range(len(t[1])), d.p.r.randint(1, len(t[1])))
    d.node(name, [("input cluster", c)], [t[1][i] for i in k], lambda v: tuple(v[i] for i in k),
           ' fields="%s"' % ",".join(t[1][i][0] for i in k))


# --- structures ---------------------------------------------------------------------------------
def tunnels_in(d, body, uid, n, index_ok):
    got = []
    for _ in range(n):
        s, t = d.pick(lambda t: True)
        # one tunnel per object: with a second one for the same wire LabVIEW's optimiser ends LabVIEW at random
        # (docs/labview-crash-signatures.md, dfir_26_3.dll+0x168EC)
        if index_ok and "'obj'" in repr(t) and any(s == x[0] for x in got):
            continue
        ix = index_ok and is_arr(t) and d.p.r.random() < .7
        u = d.p.new(); inner = body.net(t[1] if ix else t)
        got.append((s, inner, ix))
        body.xml.append('<Tunnel _id="In%d" inputs="value:%s"%s outputs="value:%s" uid="%d" uid_parent="%s"/>'
                        % (len(got), s, ' mode="index"' if ix else "", inner, u, uid))
    return got


def fill(body, n):
    done = tries = 0
    while done < n and tries < n * 8:
        tries += 1
        pool = body.p.pool if body.depth < DEPTH and body.p.uid < SIZE else body.p.flat
        k = body.p.r.choice(pool)
        mark = (len(body.nets), len(body.ops), len(body.xml))
        try:
            OPS[k](body, k); done += 1
        except Skip:
            del body.nets[mark[0]:], body.ops[mark[1]:], body.xml[mark[2]:]


@op("For Loop", "While Loop")
def loop(d, name):
    r, u = d.p.r, d.p.new()
    body = Diagram(d.p, str(u), d.depth + 1)
    wh = name[0] == "W"
    i = body.net("int32")
    ins = tunnels_in(d, body, u, r.randint(1, 3), not wh)
    maxin = ""
    if not wh and (r.random() < .5 or not any(x[2] for x in ins)):
        maxin = d.const("int32", r.choice([0, 1, 2, 3, 5]), r.random() < .5)[0]
    regs = []
    for _ in range(r.randint(0, 2)):
        s, t = d.pick(lambda t: not is_arr(t) or r.random() < .4)
        if t in ("string",) : pass
        regs.append((s, t, body.net(t), d.p.new(), d.p.new(), d.p.new()))
    stop_at = body.const("int32", r.randint(0, 4))[0] if wh else None
    fbs = []
    for _ in range(r.random() < .35):
        t = r.choice(["int32", "double", "string", "bool"]); init = d.pick(lambda q: q == t); fbs.append((init[0], body.net(t), t, d.p.new()))
    fill(body, r.randint(2, 6))
    nexts = []
    for init, prev, t, fu in fbs:
        nxt = body.pick(lambda q: q == t)[0]; nexts.append(nxt); d.p.maker[prev] = "Feedback Node"; d.p.used.append("Feedback Node")
        body.xml.append('<Node _name="Feedback Node" inputs="initializer:%s,next value:%s" outputs="previous value:%s" uid="%d" uid_parent="%d"/>' % (init, nxt, prev, fu, u))
    held = {}
    cond = kind = None
    if wh:
        kind = r.choice(["stop", "continue"])
        nm = "Greater Or Equal?" if kind == "stop" else "Less?"
        o, f = CMP[nm]
        cond = body.node(nm, [("x", i), ("y", stop_at)], [(o, "bool")], lambda x, y: (f(x, y),))[0]
        body.xml.append('<Condition inputs="value:%s" uid="%d" uid_parent="%d"%s/>' % (cond, d.p.new(), u, ' value="stop"' if kind == "stop" else ""))
    regout = []
    for s, t, inner, a, b, c in regs:
        nxt = body.pick(lambda q: q == t)[0]; on = d.net(t); regout.append((nxt, on)); d.p.maker[on] = name + " shift register"
        body.xml.append('<ShiftReg uid="%d" uid_parent="%d"><Left inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>'
                        '<Right inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/></ShiftReg>' % (a, u, s, inner, b, a, nxt, on, c, a))
    outs = []
    for k in range(r.randint(1, 4)):
        mode = r.choice(["last", "index", "index", "concat", "condindex"])
        s, t = body.pick(lambda q: is_arr(q) if mode == "concat" else not is_arr(q) and not is_a2(q) if "index" in mode else True)
        cn = body.pick(lambda q: q == "bool")[0] if mode == "condindex" else None
        ot = arr(t) if "index" in mode else t
        on = d.net(ot); outs.append((mode, s, cn, on, ot)); d.p.maker[on] = "%s tunnel %s" % (name, mode); d.p.used.append(d.p.maker[on])
        body.xml.append('<Tunnel _id="Out%d"%s inputs="value:%s"%s outputs="value:%s" uid="%d" uid_parent="%d"/>' % (
            k + 1, ' cond="%s"' % cn if cn else "", s, "" if mode == "last" else ' mode="%s"' % mode.replace("cond", ""), on, d.p.new(), u))
    d.xml.append('<Structure _name="%s" count="%s"%s uid="%d" uid_parent="%s">%s</Structure>' % (
        name, i, "" if wh else ' maxin="%s" maxout=""' % maxin, u, d.uid, "\n".join(body.xml)))
    d.p.used.append(name)

    def run(e):
        n = min(([e[maxin]] if maxin else []) + [len(e[s]) for s, _, ix in ins if ix]) if not wh else 1 << 30
        res = {o[3]: default(o[4]) for o in outs}
        state = [e[x[0]] for x in regs]
        k = 0; held.clear()
        while k < n:
            q = {i: k}
            for s, inner, ix in ins: q[inner] = e[s][k] if ix else e[s]
            for x, v in zip(regs, state): q[x[2]] = v
            for x in fbs: q[x[1]] = held.get(x[1], e[x[0]])
            body.run(q)
            for x, nx in zip(fbs, nexts): held[x[1]] = q[nx]
            state = [q[nx] for nx, _ in regout]
            for mode, s, cn, on, _ in outs:
                if mode == "last": res[on] = q[s]
                elif mode == "concat": res[on] = res[on] + q[s]
                elif cn is None or q[cn]: res[on] = res[on] + [q[s]]
            k += 1
            if wh and q[cond] == (kind == "stop"): break
            if k > 200: raise Skip()
        e.update(res)
        for (_, on), v in zip(regout, state): e[on] = v
    d.ops.append(run)


@op("Case Structure")
def case(d, name):
    r, u = d.p.r, d.p.new()
    s, st = d.pick(lambda t: t in ("bool", "int32", "string", "uint8") or is_enum(t))
    if st == "bool": frames = [("True", lambda v: v), ("False", lambda v: not v)]
    elif st == "string":
        w = r.sample(["", "a", "Ab", "x y", "42"], 2)
        frames = [('"%s"' % w[0], lambda v: v == w[0]), ('"%s"' % w[1], lambda v: v == w[1]), ("Default", lambda v: True)]
    elif is_enum(st):
        k = len(st[2]); q = ['"%s"' % esc(x) for x in st[2]]; a, b = sorted(r.sample(range(k + 1), 2)); how = r.choice(["range", "list", "all"])
        if how == "all": frames = [(x, lambda v, i=i: v == i) for i, x in enumerate(q)]      # every item its own frame, no Default
        else:
            sel = "%s..%s" % (q[a], q[b - 1]) if how == "range" and b - a > 1 else ", ".join(q[a:b])
            frames = [(sel, lambda v, a=a, b=b: a <= v < b), ("Default", lambda v: True)]
        if r.random() < .5: frames.reverse()
    else:
        a = r.randint(0, 3)
        frames = [(str(a), lambda v: v == a), ("%d..%d" % (a + 1, a + 3), lambda v: a < v <= a + 3),
                  ("%d, %d.." % (a + 5, a + 8), lambda v: v == a + 5 or v >= a + 8), ("Default", lambda v: True)]
        if r.random() < .5: frames = [frames[-1]] + frames[:-1]
    ins = [d.pick(lambda t: True) for _ in range(r.randint(1, 3))]
    xml = ['<Tunnel _id="In%d" inputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, n, d.p.new(), u) for k, (n, _) in enumerate(ins)]
    types = [d.pick(lambda t: True)[1] for _ in range(r.randint(1, 3))]
    unw = [r.random() < .3 for _ in types]
    bodies = []
    for lab, test in frames:
        f = d.p.new(); b = Diagram(d.p, str(f), d.depth + 1)
        sel = b.net(st) if st != "bool" else ""
        inner = []
        for k, (n, t) in enumerate(ins):
            q = b.net(t); inner.append((n, q))
            b.xml.append('<Tunnel _id="In%d" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, q, d.p.new(), f))
        fill(b, r.randint(0, 4))
        outs = []
        for k, t in enumerate(types):
            if unw[k] and bodies and r.random() < .5: q = ""
            else:
                try: q = b.pick(lambda x: x == t)[0]
                except Skip: q = b.const(t)[0]
            outs.append(q)
            b.xml.append('<Tunnel _id="Out%d" inputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, q, d.p.new(), f))
        bodies.append((test, sel, inner, b, outs))
        xml.append('<CaseFrame selector=%s selectout="%s" uid="%d" uid_parent="%d">%s</CaseFrame>' % (quoteattr(lab), sel, f, u, "\n".join(b.xml)))
    on = []
    for k, t in enumerate(types):
        n = d.net(t); on.append(n); d.p.maker[n] = "Case Structure tunnel" + (" default if unwired" if unw[k] else "")
        xml.append('<Tunnel _id="Out%d"%s outputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, ' cond="true"' if unw[k] else "", n, d.p.new(), u))
    d.xml.append('<Structure _name="Case Structure" selectin="%s" uid="%d" uid_parent="%s">%s</Structure>' % (s, u, d.uid, "\n".join(xml)))
    d.p.used.append(name)
    order = sorted(range(len(frames)), key=lambda k: frames[k][0] == "Default")

    def run(e):
        for k in order:
            test, sel, inner, b, outs = bodies[k]
            if test(e[s]):
                q = {n: e[m] for m, n in inner}
                if sel: q[sel] = e[s]
                b.run(q)
                for n, o, t in zip(on, outs, types): e[n] = q[o] if o else default(t)
                return
    d.ops.append(run)


# --- wider coverage: float maths, extremes, ranges, 2D arrays, positional clusters, text, sequences
def skip(): raise Skip()


def nanless(f):
    def g(v):
        try: r = f(v)
        except (ValueError, OverflowError, ZeroDivisionError): raise Skip()
        return r
    return g


FLOATFN = {"Square Root": ("x", "sqrt(x)", lambda v: math.sqrt(v) if v >= 0 else math.nan),
           "Reciprocal": ("x", "1/x", lambda v: 1 / v if v else math.copysign(math.inf, v)),
           "Sine": ("x", "sin(x)", math.sin), "Cosine": ("x", "cos(x)", math.cos),
           "Exponential": ("x", "exp(x)", lambda v: math.exp(v) if v < 700 else math.inf)}


@op(*FLOATFN)
def floatfn(d, name):
    i, o, f = FLOATFN[name]
    a, ta = d.pick(lambda t: numeric(t) and (scalar_of(t) == "double" or scalar_of(t) in INTS)); g = nanless(f)
    h = lambda v: g(float(v)) if abs(v) < 1e6 or name in ("Square Root", "Reciprocal", "Exponential") else skip()
    d.node(name, [(i, a)], [(o, arr("double") if is_arr(ta) else "double")], lambda x: ([h(v) for v in x] if is_arr(ta) else h(x),))


@op("Array Max & Min")
def amaxmin(d, name):
    a, t = d.pick(lambda t: is_arr(t) and (t[1] in INTS or t[1] == "string"))

    def f(x):
        if not x: return default(t[1]), -1, default(t[1]), -1
        return max(x), x.index(max(x)), min(x), x.index(min(x))
    d.node(name, [("array", a)], [("max value", t[1]), ("max index (indices)", "int32"), ("min value", t[1]), ("min index (indices)", "int32")], f)


@op("In Range and Coerce")
def inrange(d, name):
    x, t = d.pick(lambda t: t in INTS or t == "double")
    lo, hi = sorted([d.p.value(t), d.p.value(t)])
    il, ih = d.p.r.random() < .5, d.p.r.random() < .5
    d.node(name, [("lower limit", d.const(t, lo)[0]), ("x", x), ("upper limit", d.const(t, hi)[0])], [("In Range?", "bool"), ("coerced(x)", t)],
           lambda a, v, b: ((v >= a if il else v > a) and (v <= b if ih else v < b), min(max(v, a), b)),
           ' includeLow="%s" includeHigh="%s"' % (str(il).lower(), str(ih).lower()))


@op("Bundle")
def bundle(d, name):
    n = [d.pick(lambda t: not is_clu(t) and not is_a2(t)) for _ in range(d.p.r.randint(1, 5))]
    d.node(name, [("element", x) for x, _ in n] + [("cluster", "")],
           [("output cluster", ("clu", tuple(("m%d" % i, t) for i, (_, t) in enumerate(n))))], lambda *v: (tuple(v),))


@op("Unbundle")
def unbundle(d, name):
    c, t = d.pick(is_clu)
    d.node(name, [("cluster", c)], [(n if named(t) else "element", x) for n, x in t[1]], lambda v: tuple(v))


@op("Build 2D")
def build2(d, name):
    a, t = d.pick(lambda t: is_arr(t) and not is_clu(t[1])); n = [a] + [d.pick(lambda q: q == t)[0] for _ in range(d.p.r.randint(0, 3))]

    def f(*v):
        w = max(len(x) for x in v)
        return ([x + [default(t[1])] * (w - len(x)) for x in v],)
    d.node("Build Array", [("element", x) for x in n], [("appended array", arr2(t[1]))], f)


def rect(x): return (len(x), len(x[0]) if x else 0)


@op("Transpose 2D Array")
def transpose(d, name):
    a, t = d.pick(is_a2)
    d.node(name, [("2D array", a)], [("transposed array", t)], lambda x: ([list(q) for q in zip(*x)],))


@op("Index 2D")
def index2(d, name):
    a, t = d.pick(is_a2); how = d.p.r.choice(["cell", "row", "column"]); i, j = idx(d, 4)[0], idx(d, 4)[0]
    z = default(t[1])
    if how == "cell":
        d.node("Index Array", [("array", a), ("index (row)", i), ("index (col)", j)], [("element", t[1])],
               lambda x, r, c: (x[r][c] if r < len(x) and c < rect(x)[1] else z,))
    elif how == "row":
        d.node("Index Array", [("array", a), ("index (row)", i), ("disabled index (col)", "")], [("subarray", arr(t[1]))],
               lambda x, r: (x[r] if r < len(x) else [],))
    else:
        d.node("Index Array", [("array", a), ("disabled index (row)", ""), ("index (col)", j)], [("subarray", arr(t[1]))],
               lambda x, c: ([q[c] for q in x] if c < rect(x)[1] else [],))


@op("Array Size 2D")
def size2(d, name):
    a, t = d.pick(is_a2)
    d.node("Array Size", [("array", a)], [("size(s)", arr("int32"))], lambda x: (list(rect(x)),))


@op("Reshape Array")
def reshape(d, name):
    a, t = d.pick(lambda t: is_arr(t) or is_a2(t)); two_d = d.p.r.random() < .5
    n = [d.const("int32", d.p.r.randint(1, 4))[0] for _ in range(1 + two_d)]

    def f(x, *k):
        flat = [v for q in x for v in q] if is_a2(t) else list(x)
        want = math.prod(k); flat = (flat + [default(t[1])] * want)[:want]
        return ([flat[i:i + k[1]] for i in range(0, want, k[1])] if two_d else flat,)
    d.node(name, [("array", a)] + [("dimension size", x) for x in n], [("output array", (arr2 if two_d else arr)(t[1]))], f)


@op("Array To Cluster")
def a2c(d, name):
    a, t = d.pick(lambda t: is_arr(t) and not is_clu(t[1])); n = d.p.r.randint(1, 5)
    ct = ("clu", tuple(("e%d" % i, t[1]) for i in range(n)))
    c = d.node(name, [("array", a)], [("cluster", ct)], lambda x: (tuple((x + [default(t[1])] * n)[:n]),), ' elements="%d"' % n)[0]
    if d.p.r.random() < .7:
        d.node("Cluster To Array", [("cluster", c)], [("array", t)], lambda v: (list(v),))


@op("Index & Bundle Cluster Array")
def ibca(d, name):
    n = [d.pick(lambda t: is_arr(t) and not is_clu(t[1])) for _ in range(d.p.r.randint(2, 4))]
    d.node(name, [("component array", x) for x, _ in n],
           [("array of clusters", arr(("clu", tuple(("m%d" % i, t[1]) for i, (_, t) in enumerate(n)))))], lambda *v: ([tuple(q) for q in zip(*v)],))


@op("Format Into String")
def fis(d, name):
    n = [d.pick(lambda t: t in INTS or t == "string" or t == "double") for _ in range(d.p.r.randint(1, 4))]
    # %.; fixes the decimal point whatever the station's locale
    fmt = "%.;" + "|".join("%s" if t == "string" else "%.3f" if t == "double" else "%d" for _, t in n)
    ini = d.pick(lambda t: t == "string")[0]

    def f(i, *v):
        if any(isinstance(x, float) and (not math.isfinite(x) or abs(x) > 1e15) for x in v): raise Skip()     # LabVIEW prints about 17 digits, then zeros
        if sum(len(x) for x in v + (i,) if isinstance(x, str)) > 1e5: raise Skip()      # doubles per loop pass
        return (i + fmt[3:] % v,)
    d.node(name, [("format string", d.const("string", fmt)[0]), ("initial string", ini)] + [("input %d" % (i + 1), x) for i, (x, _) in enumerate(n)],
           [("resulting string", "string")], lambda m, i, *v: f(i, *v))


@op("Expression Node")
def expr(d, name):
    a, t = d.pick(lambda t: t == "double"); text, f = d.p.r.choice([("x*2+1", lambda x: x * 2 + 1), ("(x-3)/4", lambda x: (x - 3) / 4), ("x**2", lambda x: x * x)])
    d.node(name, [("input", a)], [("output", "double")], lambda x: (f(x),), ' text="%s"' % text)


@op("Empty Array?", "Empty String/Path?")
def empty(d, name):
    if name == "Empty Array?": d.node(name, [("array", d.pick(lambda t: is_arr(t) or is_a2(t))[0])], [("empty?", "bool")], lambda x: (not x or x == [[]] * len(x),))
    else: d.node(name, [("string/path", d.pick(lambda t: t == "string")[0])], [("empty?", "bool")], lambda x: (not x,))


@op("Cluster maths")
def clumath(d, name):
    n = d.p.r.randint(2, 3); t = d.p.r.choice(["double", "int32"])
    ct = ("clu", tuple(("m%d" % i, t) for i in range(n)))
    c = d.node("Bundle", [("element", d.pick(lambda q: q == t)[0]) for _ in range(n)] + [("cluster", "")], [("output cluster", ct)], lambda *v: (tuple(v),))[0]
    b = d.pick(lambda q: q == t or q == ct); out, f = ARITH[d.p.r.choice(["Add", "Multiply"])]
    nm = [k for k in ARITH if ARITH[k][0] == out][0]
    d.node(nm, [("x", c), ("y", b[0])], [(out, ct)], lambda x, y: (tuple(conv(t, f(v, y[i] if b[1] == ct else y)) for i, v in enumerate(x)),))


@op("Flat Sequence Frame")
def sequence(d, name):
    u = d.p.new(); body = Diagram(d.p, str(u), d.depth + 1); ins = tunnels_in(d, body, u, d.p.r.randint(1, 3), False); fill(body, d.p.r.randint(1, 4)); outs = []
    for k in range(d.p.r.randint(1, 3)):
        s, t = body.pick(lambda q: True); on = d.net(t); outs.append((s, on)); d.p.maker[on] = "sequence tunnel"
        body.xml.append('<Tunnel _id="Out%d" inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (k + 1, s, on, d.p.new(), u))
    d.xml.append('<Structure _name="%s" uid="%d" uid_parent="%s">%s</Structure>' % (name, u, d.uid, "\n".join(body.xml))); d.p.used.append(name)

    def run(e):
        q = {inner: e[s] for s, inner, _ in ins}; body.run(q)
        for s, on in outs: e[on] = q[s]
    d.ops.append(run)


# --- helpers for nodes that carry refnums and errors, used by the ops_*.py files
def raw(d, name, ins, outs, fn):
    """Like Diagram.node, but outs are (terminal, type, use): "show" is a net other nodes may read,
    "wire" one only this session uses (a refnum, an error), "" an unwired terminal."""
    u = d.p.new(); d.p.used.append(name); on = []
    for _, t, use in outs:
        n = d.net(t) if use == "show" else "%d.v" % d.p.new() if use else ""
        if use == "show": d.p.maker[n] = name
        on.append(n)
    d.xml.append("<Node _name=%s inputs=%s outputs=%s uid=\"%d\" uid_parent=\"%s\"/>" % (
        quoteattr(name), quoteattr(",".join("%s:%s" % (esc(a), n) for a, n in ins)),
        quoteattr(",".join("%s:%s" % (esc(a), n) for (a, _, _), n in zip(outs, on))), u, d.uid))
    src = [n for _, n in ins if n]

    def run(e):
        for n, v in zip(on, fn(*[e[s] for s in src])):
            if n: e[n] = v
    d.ops.append(run)
    return on


def tun(d, n, k, mode=""):
    """A tunnel into loop body d; the inner net is for the caller only."""
    q = "%d.v" % d.p.new()
    d.xml.append('<Tunnel _id="In%d"%s inputs="value:%s" outputs="value:%s" uid="%d" uid_parent="%s"/>' % (k, ' mode="index"' if mode else "", n, q, d.p.new(), d.uid))
    return q


DEPTH, SIZE = 2, 9000      # structures nest in structures below this depth (--depth), until a program has this many uids
STRUCT = ["For Loop", "While Loop", "Case Structure", "Flat Sequence Frame"]   # weighted up; an ops file may append
SETUP = []                                                                      # setup(program, top) an ops file runs after the first constants
FINISH = []                                                                     # likewise, after the last node and before the indicators
PARTS = []                                                                      # sub-choices an op offers to --only; likewise


class Program:
    def __init__(self, seed, nodes, only=None):
        self.r, self.uid, self.used, self.maker = random.Random(seed), 5000, [], {}
        self.seed, self.files, self.decor, self.names = seed, {}, lambda t, v: "", []       # files: a callee or typedef the program needs, by name
        self.types = {}; self.trail = []; self.sync = [k for k in PARTS if only and k in only]
        names = [k for k in OPS if not only or k in only]
        self.flat = [k for k in names if k not in STRUCT] or ["Add"]
        self.pool = self.flat + [k for k in names if k in STRUCT for _ in range(5)]
        d = self.top = Diagram(self, "root", 0)
        self.clu = ("clu", (("A", "double"), ("B", "string"), ("C", "int32"), ("D", "bool")))
        for t in ["double", "single", "int32", "int32", "bool", "bool", "string", "string", arr("int32"), arr("double"),
                  arr("string"), arr("bool"), self.clu, arr(self.clu)] + self.r.sample(list(INTS), 3):
            d.const(t, control=self.r.random() < .6)
        self.names = names
        for f in SETUP: f(self, d)
        fill(d, nodes)
        for f in FINISH: f(self, d)
        env = d.run({})
        self.expected = {}
        for k, (n, t) in enumerate(d.nets):
            if "UDClassInst" in spell(t): continue      # no panel value for an object
            u = self.new()
            d.xml.append('<Indicator _name="o%d" type=%s uid="%d" uid_parent="root" value=%s inputs="value:%s"%s/>' % (
                k, quoteattr(spell(t)), u, quoteattr(lit(t, default(t))), n, self.decor(t, default(t))))
            self.expected["o%d" % k] = {"type": spell(t), "value": jsonable(env[n]), "from": self.maker.get(n, "literal"), "net": n}

    def new(self):
        self.uid += 1
        return self.uid

    def value(self, t):
        r = self.r
        if is_arr(t): return [self.value(t[1]) for _ in range(r.randint(0, 5))]
        if is_a2(t): return [[self.value(t[1]) for _ in range(2)] for _ in range(2)]
        if is_clu(t): return tuple(self.value(x) for _, x in t[1])
        if is_enum(t): return r.randrange(len(t[2]))
        if t == "bool": return r.random() < .5
        if t == "string": return r.choice(["", "a", "Ab", "x y", "42", "Zebra", "apple", "q_1"])
        if t == "double": return r.choice([0.0, 1.0, -1.0, 0.5, 2.5, -3.5, 1e6, round(r.uniform(-100, 100), 3)])
        if t == "single": return r.choice([0.0, 1.0, 0.5, -2.25, 1024.0])
        if t not in INTS: raise Skip()      # a topic file's own type (path, time stamp, variant ...): not across a subVI's pane
        bits, sg = INTS[t]
        lo, hi = (-(1 << bits - 1), (1 << bits - 1) - 1) if sg else (0, (1 << bits) - 1)
        return r.choice([0, 1, 2, 3, 5, 7, 9, lo, hi, r.randint(max(lo, -50), min(hi, 50))])


def jsonable(v):
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)): return repr(v)
    if isinstance(v, (list, tuple)): return [jsonable(x) for x in v]
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out"); ap.add_argument("--count", type=int, default=100); ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--nodes", type=int, default=25); ap.add_argument("--only")
    ap.add_argument("--each", action="store_true", help="--count programs per operation, each using that one only")
    ap.add_argument("--depth", type=int, default=2)
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True); exp = {}; globals()["DEPTH"] = a.depth
    only = a.only.split("|") if a.only else None
    jobs = [(s, only) for s in range(a.seed, a.seed + a.count)]
    if a.each: jobs = [(a.seed + i * a.count + k, [n]) for i, n in enumerate(only or OPS) for k in range(a.count)]
    for s, names in jobs:
        try: p = Program(s, a.nodes, names)
        except (Skip, OverflowError): continue
        at_dir = lambda x: x.replace("@DIR@", os.path.abspath(a.out).replace("\\", "\\5C"))
        body = "\n".join(p.top.xml)     # a trailer element whose structure was rolled back is dropped
        with open(os.path.join(a.out, "s%d.xml" % s), "w", encoding="utf-8") as f:
            f.write('<?xml version="1.0" encoding="UTF-8"?>\n<VI _name="s%d.vi" description="Semantic oracle program %d.">\n%s\n</VI>\n%s' % (s, s, at_dir(body), "".join(t for u, t in p.trail if 'uid="%d"' % u in body)))
        for n, text in p.files.items():     # "@DIR@" is this folder, as an AIXML path
            with open(os.path.join(a.out, n if "." in n else n + ".xml"), "w", encoding="utf-8") as f: f.write(at_dir(text))
        exp["s%d" % s] = {"outputs": p.expected, "used": sorted(set(p.used)), "types": p.types, "makers": p.maker}
    with open(os.path.join(a.out, "expected.json"), "w") as f: json.dump(exp, f)
    print("%d programs, %d checked values" % (len(exp), sum(len(x["outputs"]) for x in exp.values())))


if __name__ == "__main__":
    import glob, importlib, sys
    sys.modules["generate"] = sys.modules["__main__"]      # an ops file's `from generate import *` is this module
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    for f in sorted(glob.glob(os.path.join(sys.path[0], "ops_*.py"))): importlib.import_module(os.path.basename(f)[:-3])
    main()
