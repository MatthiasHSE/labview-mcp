"""Numerics: conversions, bit operations, complex, extended, timestamps, waveforms, comparison modes,
cluster arrays and 3D arrays. Types ActiveX cannot carry (extended, complex, timestamp, waveform,
3D) live on "hidden" nets: recorded for nettypes.py, converted back on the diagram."""
import cmath, math, struct
import generate
from generate import *


def phase(p):
    """The angle; that of a zero hangs on the signs of its parts, which are not modelled (seed 197033)."""
    if p == 0 and (math.copysign(1, p.real) < 0 or math.copysign(1, p.imag) < 0): raise Skip()
    return cmath.phase(p)

from xml.sax.saxutils import quoteattr

BITS = {t: b for t, (b, _) in INTS.items()}
UINT = {b: "uint%d" % b for b in (8, 16, 32, 64)}
FLT = ("double", "single")


def hid(d, t):
    """A net this session alone reads; its type is recorded so nettypes.py checks it."""
    n = "%d.v" % d.p.new()
    d.p.types[n] = t
    return n


def cst(d, spelled, text, value):
    """A constant of a type the generator does not know; returns the net."""
    n, u = hid(d, spelled), d.p.new()
    d.xml.append('<Constant _name="k%d" type=%s uid="%d" uid_parent="%s" value=%s outputs="value:%s"/>'
                 % (u, quoteattr(spelled), u, d.uid, quoteattr(text), n))
    d.ops.append(lambda e, n=n, v=value: e.__setitem__(n, v))
    return n


def put(d, name, ins, outs, fn, attrs=""):
    """A node whose outputs are (terminal, spelled type) pairs; a type starting with '!' is hidden."""
    u = d.p.new(); d.p.used.append(name); on = []
    for _, t in outs:
        if isinstance(t, str) and t.startswith("!"): n = hid(d, t[1:]); d.p.maker[n] = name
        elif t == "": n = ""
        else: n = d.net(t); d.p.maker[n] = name
        on.append(n)
    d.xml.append("<Node _name=%s%s inputs=%s outputs=%s uid=\"%d\" uid_parent=\"%s\"/>" % (
        quoteattr(name), attrs, quoteattr(",".join("%s:%s" % (esc(a), n) for a, n in ins)),
        quoteattr(",".join("%s:%s" % (esc(a), n) for (a, _), n in zip(outs, on))), u, d.uid))
    src = [n for _, n in ins if n]

    def run(e):
        for n, v in zip(on, fn(*[e[s] for s in src])):
            if n: e[n] = v
    d.ops.append(run)
    return on


def cv(t, v):
    """conv() that also clips an infinity."""
    if t in INTS and isinstance(v, float) and math.isinf(v):
        bits, sg = INTS[t]
        return ((1 << bits - 1) - 1 if sg else (1 << bits) - 1) if v > 0 else (-(1 << bits - 1) if sg else 0)
    return conv(t, v)


def amap(f, t, v):
    """f(scalar type, value) over an array / cluster value of type t."""
    if is_arr(t): return [amap(f, t[1], x) for x in v]
    if is_clu(t): return tuple(amap(f, x, y) for (_, x), y in zip(t[1], v))
    return f(t, v)


def retype(t, leaf):
    """t with every scalar replaced by leaf(scalar)."""
    if is_arr(t): return arr(retype(t[1], leaf))
    if is_clu(t): return ("clu", tuple((n, retype(x, leaf)) for n, x in t[1]))
    return leaf(t)


numclu = lambda t: is_clu(t) and all(x in NUM for _, x in t[1])


def numval(d, kinds=("scalar", "arr", "clu")):
    """A numeric net: scalar, array, or a cluster of numbers bundled here."""
    k = d.p.r.choice(kinds)
    if k == "clu":
        src = [d.pick(lambda t: t in NUM) for _ in range(d.p.r.randint(1, 4))]
        ct = ("clu", tuple(("m%d" % i, t) for i, (_, t) in enumerate(src)))
        c = d.node("Bundle", [("element", n) for n, _ in src] + [("cluster", "")], [("output cluster", ct)], lambda *v: (tuple(v),))[0]
        return c, ct
    if k == "arr": return d.pick(lambda t: is_arr(t) and t[1] in NUM)
    return d.pick(lambda t: t in NUM)


CONVALL = {"To Byte Integer": ("8bit integer", "int8"), "To Word Integer": ("16bit integer", "int16"),
           "To Long Integer": ("32bit integer", "int32"), "To Quad Integer": ("64bit integer", "int64"),
           "To Unsigned Byte Integer": ("unsigned 8bit integer", "uint8"),
           "To Unsigned Word Integer": ("unsigned 16bit integer", "uint16"),
           "To Unsigned Long Integer": ("unsigned 32bit integer", "uint32"),
           "To Unsigned Quad Integer": ("unsigned 64bit integer", "uint64"),
           "To Double Precision Float": ("double precision float", "double"),
           "To Single Precision Float": ("single precision float", "single")}


@op("Conversion")
def conversion(d, name):
    for _ in range(d.p.r.randint(1, 3)):
        nm = d.p.r.choice(list(CONVALL)); o, t = CONVALL[nm]
        a, ta = numval(d)
        d.node(nm, [("number", a)], [(o, retype(ta, lambda x: t))], lambda x, ta=ta, t=t: (amap(lambda s, v: cv(t, v), ta, x),))


ROUND = {"Round To Nearest": ("number", "nearest integer value", round),
         "Round Toward -Infinity": ("x", "floor(x): largest int <= x", math.floor),
         "Round Toward +Infinity": ("x", "ceil(x): smallest int >= x", math.ceil)}


def rnd(f, t, v):
    if t in INTS: return v
    return v if not math.isfinite(v) else float(f(v))


@op("Round Variants")
def roundv(d, name):
    nm = d.p.r.choice(list(ROUND)); i, o, f = ROUND[nm]
    a, ta = numval(d)
    d.node(nm, [(i, a)], [(o, ta)], lambda x: (amap(lambda t, v: rnd(f, t, v), ta, x),))


@op("Sign")
def sign(d, name):
    a, ta = numval(d)

    def f(t, v):
        if v != v: raise Skip()
        s = (v > 0) - (v < 0)
        return float(s) if t in FLT else s
    d.node("Sign", [("number", a)], [("-1, 0, 1", ta)], lambda x: (amap(f, ta, x),))


@op("Square Any")
def square(d, name):
    a, ta = numval(d)
    d.node("Square", [("x", a)], [("x^2", ta)], lambda x: (amap(lambda t, v: cv(t, v * v) if t in FLT else wrap(t, v * v), ta, x),))


@op("Scale By Power Of 2")
def scale(d, name):
    a, ta = numval(d, ("scalar", "arr"))
    n = d.const("int32", d.p.r.randint(-6, 6))[0]

    def f(k):
        def g(t, v):
            if t in FLT: return cv(t, v * 2.0 ** k)
            return wrap(t, v << k) if k >= 0 else wrap(t, v >> -k)
        return g
    d.node(name, [("x", a), ("n", n)], [("x*2^n", ta)], lambda x, k: (amap(f(k), ta, x),))


@op("Quotient & Remainder Mixed")
def qrm(d, name):
    a, ta = d.pick(lambda t: t in NUM); b, tb = d.pick(lambda t: t in NUM)
    u = unify(ta, tb)
    if u is None: raise Skip()

    def f(x, y):
        x, y = conv(u, x), conv(u, y)
        if u in INTS:
            if y == 0: return x, 0
            q = x // y; return wrap(u, x - q * y), wrap(u, q)
        if y == 0 or not math.isfinite(x / y): raise Skip()
        q = float(math.floor(x / y)); return conv(u, x - y * q), conv(u, q)
    d.node("Quotient & Remainder", [("x", a), ("y", b)], [("x-y*floor(x/y)", u), ("floor(x/y)", u)], f)


# --- bit operations ------------------------------------------------------------------------------
def intval(d, pred=lambda t: True, kinds=("scalar", "arr")):
    k = d.p.r.choice(kinds)
    if k == "arr": return d.pick(lambda t: is_arr(t) and t[1] in INTS and pred(t[1]))
    return d.pick(lambda t: t in INTS and pred(t))


@op("Logical Shift", "Rotate")
def shift(d, name):
    a, ta = intval(d)
    u = scalar_of(ta); bits = BITS[u]
    n = d.const("int32", d.p.r.choice([0, 1, -1, 3, -3, 7, -7, 8, 15, 31, -31, 32, -32, 63, 64, -70, 70]))[0]

    def g(k):
        def f(t, v):
            x = v & ((1 << bits) - 1)
            if name == "Logical Shift":
                x = 0 if abs(k) >= bits else (x << k if k >= 0 else x >> -k)
            else:
                k2 = k % bits; x = (x << k2 | x >> (bits - k2))
            return wrap(u, x)
        return f
    o = "x << y" if name == "Logical Shift" else "x rotated left by y"
    d.node(name, [("x", a), ("y", n)], [(o, ta)], lambda x, k: (amap(g(k), ta, x),))


@op("Split Number")
def split(d, name):
    a, ta = intval(d, lambda t: BITS[t] > 8)
    u = scalar_of(ta); h = BITS[u] // 2; ht = UINT[h]
    t = arr(ht) if is_arr(ta) else ht
    hi = lambda _, v: (v & ((1 << BITS[u]) - 1)) >> h
    lo = lambda _, v: v & ((1 << h) - 1)
    r = put(d, name, [("x", a)], [("hi(x)", t), ("lo(x)", t)], lambda x: (amap(hi, ta, x), amap(lo, ta, x)))


@op("Join Numbers")
def join(d, name):
    a, ta = intval(d, lambda t: BITS[t] < 64, ("scalar",))
    b, tb = d.pick(lambda t: t == ta)
    bits = BITS[ta]; t = UINT[bits * 2]
    d.node("Join Numbers", [("hi", a), ("lo", b)], [("(hi.lo)", t)],
           lambda h, l: ((h & ((1 << bits) - 1)) << bits | (l & ((1 << bits) - 1)),))


@op("Swap Bytes", "Swap Words")
def swap(d, name):
    a, ta = intval(d)
    u = scalar_of(ta); bits = BITS[u]

    def f(_, v):
        x = v & ((1 << bits) - 1)
        step = 8 if name == "Swap Bytes" else 16
        if bits >= 2 * step:
            r = 0
            for k in range(0, bits, 2 * step):
                lo = x >> k & ((1 << step) - 1); hi = x >> (k + step) & ((1 << step) - 1)
                r |= lo << (k + step) | hi << k
            x = r
        return wrap(u, x)
    d.node(name, [("anything", a)], [("byte swapped" if name == "Swap Bytes" else "word swapped", ta)], lambda x: (amap(f, ta, x),))


# --- flattening ----------------------------------------------------------------------------------
FMT = {"int8": "b", "int16": "h", "int32": "i", "int64": "q", "uint8": "B", "uint16": "H", "uint32": "I", "uint64": "Q",
       "double": "d", "single": "f"}


def flat(t, v, top=True):
    """LabVIEW's flattened data, big-endian."""
    if is_arr(t): return struct.pack(">i", len(v)) + b"".join(flat(t[1], x, False) for x in v)
    if is_clu(t): return b"".join(flat(x, y, False) for (_, x), y in zip(t[1], v))
    if t == "bool": return b"\1" if v else b"\0"
    if t == "string": return struct.pack(">i", len(v)) + v.encode("latin-1")
    return struct.pack(">" + FMT[t], v if v == v else skip())      # the sign bit of a NaN is nobody's promise


def sized(t):
    return t in FMT


def flattens(t):
    """A type `flat` knows: another topic's (a path, an enum, a variant) has no model here."""
    if is_arr(t): return flattens(t[1])
    if is_clu(t): return all(flattens(x) for _, x in t[1])
    return t in FMT or t in ("bool", "string")


@op("Flatten To String")
def flatten(d, name):
    a, ta = d.pick(flattens)
    data = lambda v: flat(ta, v)            # `prepend size` defaults to true, for a top-level string too
    s = put(d, "Flatten To String", [("anything", a)], [("data string", "!string")], lambda v: (data(v),))[0]
    d.node("String To Byte Array", [("string", s)], [("unsigned byte array", arr("uint8"))], lambda b: (list(b),))
    if d.p.r.random() < .6:
        k = cst(d, spell(ta), lit(ta, default(ta)), default(ta)) if not (is_clu(ta) and named(ta)) else None
        if k is None: return
        o = put(d, "Unflatten From String", [("binary string", s), ("type", k)], [("value", ta)], lambda b, _, a=a: (None,))
        d.ops.pop()
        d.ops.append(lambda e, o=o[0], a=a: e.__setitem__(o, e[a]))


@op("Type Cast")
def typecast(d, name):
    r = d.p.r
    a, ta = d.pick(lambda t: sized(t) or t == "string" or (is_arr(t) and sized(t[1])))
    if is_arr(ta): raw_ = lambda v: b"".join(flat(ta[1], x) for x in v)
    elif ta == "string": raw_ = lambda v: v.encode("latin-1")
    else: raw_ = lambda v: flat(ta, v)
    to = r.choice(list(FMT) + [arr(x) for x in FMT])
    k = cst(d, spell(to), lit(to, default(to)), default(to))

    def f(v, _):
        b = raw_(v)
        if is_arr(to):
            w = struct.calcsize(">" + FMT[to[1]])
            if len(b) % w: raise Skip()
            out = [struct.unpack(">" + FMT[to[1]], b[i:i + w])[0] for i in range(0, len(b), w)]
            if any(isinstance(x, float) and x != x for x in out): raise Skip()
            return (out,)
        w = struct.calcsize(">" + FMT[to])
        if len(b) != w: raise Skip()
        out = struct.unpack(">" + FMT[to], b)[0]
        if isinstance(out, float) and out != out: raise Skip()
        return (out,)
    d.node(name, [("x", a), ("type", k)], [("*(type *) &x", to)], f)


@op("Boolean Array")
def boolarr(d, name):
    if d.p.r.random() < .5:
        a, ta = d.pick(anyint)
        b = d.node("Number To Boolean Array", [("number", a)], [("Boolean array", arr("bool"))],
                   lambda v: ([bool((v >> i) & 1) for i in range(BITS[ta])],))[0]
        a2 = d.p.r.random() < .5
        if a2:
            d.node("Boolean Array To Number", [("Boolean array", b)], [("number", "uint32")],
                   lambda x: (sum(1 << i for i, q in enumerate(x[:32]) if q),))
    else:
        b, _ = d.pick(lambda t: t == arr("bool"))
        d.node("Boolean Array To Number", [("Boolean array", b)], [("number", "uint32")],
               lambda x: (sum(1 << i for i, q in enumerate(x[:32]) if q),))


# --- extended ------------------------------------------------------------------------------------
@op("Extended")
def extended(d, name):
    """Values that double holds exactly, so the model's doubles are the extended results."""
    r = d.p.r
    isarr = r.random() < .4
    wrapa = lambda v: v
    a, ta = d.pick(lambda t: (t[1] if is_arr(t) else t) in ("int16", "int32", "uint8", "int8", "single") and is_arr(t) == isarr)
    t = "!array{extended}" if isarr else "!extended"
    x = put(d, "To Extended Precision Float", [("number", a)], [("extended precision float", t)],
            lambda v: ([float(q) for q in v] if isarr else float(v),))[0]
    lv = lambda f, v: [f(q) for q in v] if isarr else f(v)
    for _ in range(r.randint(1, 3)):
        k = r.choice(["Add", "Multiply", "Subtract", "Increment", "Negate", "Square Root", "Absolute Value"])
        if k in ("Add", "Multiply", "Subtract"):
            c = r.choice([0.5, 2.0, -4.0, 3.0])
            y = cst(d, "extended", repr(c), c)
            f = ARITH[k][1]; o = ARITH[k][0]
            x = put(d, k, [("x", x), ("y", y)], [(o, t)], lambda v, c, f=f: (lv(lambda q: f(q, c), v),))[0]
        else:
            o, f = {"Increment": ("x+1", lambda q: complex(q.real + 1, q.imag) if isinstance(q, complex) else q + 1), "Negate": ("-x", lambda q: -q), "Absolute Value": ("abs(x)", abs),
                    "Square Root": ("sqrt(x)", lambda q: math.sqrt(q) if q >= 0 else math.nan)}[k]
            x = put(d, k, [("x", x)], [(o, t)], lambda v, f=f: (lv(f, v),))[0]
    d.node("To Double Precision Float", [("number", x)], [("double precision float", arr("double") if isarr else "double")], lambda v: (v,))


# --- complex -------------------------------------------------------------------------------------
def cfin(z):
    if not (math.isfinite(z.real) and math.isfinite(z.imag)): raise Skip()
    return z


@op("Complex")
def cplx(d, name):
    r = d.p.r
    pres = r.choice(["complexdouble", "complexsingle", "complexextended"])
    isarr = r.random() < .35
    single = pres == "complexsingle"
    scal = "single" if single else "extended" if pres == "complexextended" else "double"
    ht = lambda t: "!array{%s}" % t if isarr else "!" + t
    lv = lambda f, *v: [f(*q) for q in zip(*v)] if isarr else f(*v)
    # bound per operation: `single` changes when a double joins, and the earlier ops ran in single
    rounder = lambda s: (lambda z: complex(f32(z.real), f32(z.imag))) if s else (lambda z: z)
    sn = rounder(single)
    if isarr:
        a, _ = d.pick(lambda t: t == arr("double") or t == arr("int32"))
        b, _ = d.pick(lambda t: t == arr("double") or t == arr("int32"))
    else:
        a, _ = d.pick(lambda t: t in ("double", "int32", "int16", "uint8"))
        b, _ = d.pick(lambda t: t in ("double", "int32", "int16", "uint8"))
    # parts converted to the matching precision first
    tn = {"single": ("To Single Precision Float", "single precision float"), "extended": ("To Extended Precision Float", "extended precision float"),
          "double": ("To Double Precision Float", "double precision float")}[scal]
    ca = put(d, tn[0], [("number", a)], [(tn[1], ht(scal))], lambda v, c=f32 if single else float: (lv(c, v),))[0]
    cb = put(d, tn[0], [("number", b)], [(tn[1], ht(scal))], lambda v, c=f32 if single else float: (lv(c, v),))[0]
    if r.random() < .6:
        z = put(d, "Re/Im To Complex", [("x", ca), ("y", cb)], [("x + iy", ht(pres))], lambda x, y, sn=sn: (lv(lambda p, q: sn(complex(p, q)), x, y),))[0]
    else:
        z = put(d, "Polar To Complex", [("r", ca), ("theta", cb)], [("r * e^(i*theta)", ht(pres))],
                # a huge angle's argument reduction differs between LabVIEW and Python
                lambda x, y, sn=sn: (lv(lambda p, q: sn(cfin(p * cmath.exp(1j * (q if abs(q) < 1e4 else skip())))), x, y),))[0]
    for _ in range(r.randint(0, 3)):
        k = r.choice(["Add", "Multiply", "Subtract", "Divide", "Negate", "Complex Conjugate", "Square", "Increment", "Add Real"])
        if k in ("Add", "Multiply", "Subtract", "Divide"):
            c = complex(r.choice([1.0, 2.0, -0.5]), r.choice([0.0, 1.0, -2.0]))
            y = cst(d, pres, "%r%s%ri" % (c.real, "+" if c.imag >= 0 else "", c.imag), c)
            o = {"Add": "x+y", "Multiply": "x*y", "Subtract": "x-y", "Divide": "x/y"}[k]
            f = {"Add": lambda p, q: p + q, "Multiply": lambda p, q: p * q, "Subtract": lambda p, q: p - q, "Divide": lambda p, q: p / q}[k]
            z = put(d, k, [("x", z), ("y", y)], [(o, ht(pres))], lambda x, c, f=f, sn=sn: (lv(lambda p: sn(f(p, c)), x),))[0]
        elif k == "Add Real":
            s, st = d.pick(lambda t: t in ("double", "int32"))
            if single and st == "double": pres, single, scal, sn = "complexdouble", False, "double", rounder(False)   # precision: the widest float
            z = put(d, "Add", [("x", z), ("y", s)], [("x+y", ht(pres))], lambda x, s, sn=sn: (lv(lambda p: sn(p + s), x),))[0]
        else:
            tm, o, f = {"Negate": ("Negate", "-x", lambda p: -p), "Complex Conjugate": ("Complex Conjugate", "x - iy", lambda p: p.conjugate()),
                        "Square": ("Square", "x^2", lambda p: p * p), "Increment": ("Increment", "x+1", lambda p: complex(p.real + 1, p.imag))}[k]
            tin = "x + iy" if k == "Complex Conjugate" else "x"
            z = put(d, tm, [(tin, z)], [(o, ht(pres))], lambda x, f=f, sn=sn: (lv(lambda p: sn(f(p)), x),))[0]
    end = r.choice(["reim", "polar", "abs"])
    out = arr("double") if isarr else "double"
    if end == "reim":
        x, y = put(d, "Complex To Re/Im", [("x + iy", z)], [("x", ht(scal)), ("y", ht(scal))],
                   lambda v: (lv(lambda p: p.real, v), lv(lambda p: p.imag, v)))
    elif end == "polar":
        x, y = put(d, "Complex To Polar", [("r * e^(i*theta)", z)], [("r", ht(scal)), ("theta", ht(scal))],
                   lambda v: (lv(lambda p: (f32 if single else float)(abs(p)), v), lv(lambda p: (f32 if single else float)(phase(p)), v)))
    else:
        x = put(d, "Absolute Value", [("x", z)], [("abs(x)", ht(scal))], lambda v: (lv(lambda p: (f32 if single else float)(abs(p)), v),))[0]
        y = None
    for q in (x, y):
        # single intermediate rounding is not modelled to the last bit: compare such a result as a single
        if q and single: d.node("To Single Precision Float", [("number", q)], [("single precision float", retype(out, lambda _: "single"))], lambda v: (v,))
        elif q: d.node("To Double Precision Float", [("number", q)], [("double precision float", out)], lambda v: (v,))


# --- transcendental ------------------------------------------------------------------------------
def safe(f):
    def g(v):
        try:
            r = f(v)
        except (ValueError, ZeroDivisionError): raise Skip()
        except OverflowError: raise Skip()
        if isinstance(r, complex): raise Skip()
        return r
    return g


TRIG = {"Tangent": ("tan(x)", math.tan), "Secant": ("1/cos(x)", lambda v: 1 / math.cos(v)),
        "Cosecant": ("1/sin(x)", lambda v: 1 / math.sin(v)), "Cotangent": ("1/tan(x)", lambda v: 1 / math.tan(v)),
        "Inverse Sine": ("arcsin(x)", math.asin), "Inverse Cosine": ("arccos(x)", math.acos), "Inverse Tangent": ("arctan(x)", math.atan),
        "Hyperbolic Sine": ("sinh(x)", math.sinh), "Hyperbolic Cosine": ("cosh(x)", math.cosh), "Hyperbolic Tangent": ("tanh(x)", math.tanh),
        "Inverse Hyperbolic Sine": ("argsinh(x)", math.asinh), "Inverse Hyperbolic Cosine": ("argcosh(x)", math.acosh),
        "Inverse Hyperbolic Tangent": ("argtanh(x)", math.atanh), "Natural Logarithm": ("ln(x)", math.log),
        "Logarithm Base 10": ("log(x)", math.log10), "Logarithm Base 2": ("log2(x)", math.log2),
        "Natural Logarithm (Arg +1)": ("ln(x+1)", math.log1p), "Exponential (Arg) -1": ("exp(x) -1", math.expm1),
        "Power Of 2": ("2^x", lambda v: 2.0 ** v), "Power Of 10": ("10^x", lambda v: 10.0 ** v),
        "Sinc": ("sin(x)/x", lambda v: math.sin(v) / v if v else 1.0)}


@op("Trig")
def trig(d, name):
    nm = d.p.r.choice(list(TRIG)); o, f = TRIG[nm]
    a, ta = numval(d, ("scalar", "arr", "clu"))

    def g(t, v):
        v = float(v)
        if abs(v) > 50: raise Skip()
        r = safe(f)(v)
        return f32(r) if t == "single" else r
    d.node(nm, [("x", a)], [(o, retype(ta, lambda x: "single" if x == "single" else "double"))],
           lambda x: (amap(g, ta, x),))


@op("Sine & Cosine", "Inverse Tangent (2 Input)", "Power Of X", "Logarithm Base X")
def trig2(d, name):
    a, ta = d.pick(lambda t: t in ("double", "int32", "int16", "uint8"))
    b, tb = d.pick(lambda t: t in ("double", "int32", "int16", "uint8"))

    def chk(*v):
        if any(abs(q) > 50 for q in v): raise Skip()
        return [float(q) for q in v]
    if name == "Sine & Cosine":
        d.node(name, [("x", a)], [("sin(x)", "double"), ("cos(x)", "double")], lambda x: (math.sin(chk(x)[0]), math.cos(float(x))))
    elif name == "Inverse Tangent (2 Input)":
        d.node(name, [("y", a), ("x", b)], [("atan2(y,x)", "double")], lambda y, x: (math.atan2(*chk(y, x)),))
    elif name == "Power Of X":
        d.node(name, [("y", a), ("x", b)], [("x^y", "double")], lambda y, x: (safe(lambda p: math.pow(*p))(chk(x, y)),))
    else:
        d.node(name, [("x", a), ("y", b)], [("logx(y)", "double")], lambda x, y: (safe(lambda p: math.log(p[1]) / math.log(p[0]))(chk(x, y)),))


# --- comparison modes ----------------------------------------------------------------------------
def key(v):
    """LabVIEW's aggregate order: element by element, a shorter array first when it is a prefix."""
    return tuple(key(x) for x in v) if isinstance(v, (list, tuple)) else v


def each(f, x, y):
    """Element by element all the way down: an array FIELD of a cluster answers an array, not one value."""
    return type(x)(each(f, p, q) for p, q in zip(x, y)) if isinstance(x, (list, tuple)) else f(x, y)


@op("Compare Aggregate")
def cmpagg(d, name):
    nm = d.p.r.choice(list(CMP)); o, f = CMP[nm]
    kind = d.p.r.choice(["arr", "clu", "clu2"])
    if kind == "arr":
        a, ta = d.pick(lambda t: is_arr(t) and t[1] in NUM + ["string", "bool"])
        b, tb = d.pick(lambda t: t == ta)
        agg = d.p.r.random() < .5
        g = (lambda x, y: (f(key(x), key(y)),)) if agg else (lambda x, y: ([f(p, q) for p, q in zip(x, y)],))
        d.node(nm, [("x", a), ("y", b)], [(o, "bool" if agg else arr("bool"))], g, ' aggregate="true"' if agg else "")
        return
    if kind == "clu":
        a, ta = d.pick(named); b, tb = d.pick(lambda t: t == ta)
    else:
        n = d.p.r.randint(1, 3); t = d.p.r.choice(["double", "int32"])
        parts = [[d.pick(lambda q: q == t)[0] for _ in range(n)] for _ in range(2)]
        ta = ("clu", tuple(("m%d" % i, t) for i in range(n)))
        a, b = [d.node("Bundle", [("element", x) for x in p] + [("cluster", "")], [("output cluster", ta)], lambda *v: (tuple(v),))[0] for p in parts]
    agg = d.p.r.random() < .4
    if agg:
        d.node(nm, [("x", a), ("y", b)], [(o, "bool")], lambda x, y: (f(key(x), key(y)),), ' aggregate="true"')
    else:
        bt = retype(ta, lambda _: "bool")
        c = d.node(nm, [("x", a), ("y", b)], [(o, bt)], lambda x, y: (each(f, x, y),))[0]
        if d.p.r.random() < .5 and all(t == "bool" for _, t in bt[1]):
            d.node("Cluster To Array", [("cluster", c)], [("array", arr("bool"))], lambda v: (list(v),))


@op("Max & Min Aggregate")
def mmagg(d, name):
    kind = d.p.r.choice(["arr", "clu", "clu2"])
    if kind == "arr":
        a, ta = d.pick(lambda t: is_arr(t) and t[1] in list(INTS) + ["double", "string"])
        b, _ = d.pick(lambda t: t == ta)
        agg = d.p.r.random() < .5
        g = ((lambda x, y: (max(x, y, key=key), min(x, y, key=key))) if agg else
             (lambda x, y: ([max(p, q) for p, q in zip(x, y)], [min(p, q) for p, q in zip(x, y)])))
    else:
        a, ta = d.pick(named); b, _ = d.pick(lambda t: t == ta)
        agg = d.p.r.random() < .5
        g = ((lambda x, y: (x if key(x) >= key(y) else y, y if key(x) >= key(y) else x)) if agg else
             (lambda x, y: (each(max, x, y), each(min, x, y))))
    d.node("Max & Min", [("x", a), ("y", b)], [("max(x,y)", ta), ("min(x,y)", ta)], g, ' aggregate="true"' if agg else "")


@op("Cluster Array Sort")
def clusort(d, name):
    a, ta = d.pick(lambda t: is_arr(t) and is_clu(t[1]) and all(not is_arr(x) and not is_clu(x) for _, x in t[1][1]))
    k = d.p.r.choice(["Sort 1D Array", "Search 1D Array", "Array Max & Min"])
    if k == "Sort 1D Array":
        d.node(k, [("array", a)], [("sorted array", ta)], lambda x: (sorted(x, key=key),))
    elif k == "Search 1D Array":
        e = d.pick(lambda t: t == ta[1])[0]
        s = d.const("int32", d.p.r.randint(0, 2))[0]
        d.node(k, [("1D array", a), ("element", e), ("start index (0)", s)], [("index of element", "int32")],
               lambda x, v, s: (next((i for i in range(s, len(x)) if x[i] == v), -1),))
    else:
        def f(x):
            if not x: return default(ta[1]), -1, default(ta[1]), -1
            hi = max(range(len(x)), key=lambda i: (key(x[i]), -i)); lo = min(range(len(x)), key=lambda i: (key(x[i]), i))
            return x[hi], hi, x[lo], lo
        d.node(k, [("array", a)], [("max value", ta[1]), ("max index (indices)", "int32"), ("min value", ta[1]), ("min index (indices)", "int32")], f)


# --- 3D arrays -----------------------------------------------------------------------------------
@op("Array 3D")
def a3d(d, name):
    e, t = d.pick(lambda q: q in ("int32", "double", "bool", "string"))
    dims = [d.p.r.randint(0, 3) for _ in range(3)]
    ns = [d.const("int32", n)[0] for n in dims]
    a = put(d, "Initialize Array", [("element", e)] + [("dimension size", x) for x in ns],
            [("initialized array", "!array.3{%s}" % t)], lambda v, p, r, c: ((v, p, r, c),))[0]
    d.node("Array Size", [("array", a)], [("size(s)", arr("int32"))], lambda q: (list(q[1:]),))
    # Index Array of a 3D array is refused by the composer (1D and 2D only): not modelled


# --- timestamps ----------------------------------------------------------------------------------
@op("Timestamp")
def tstamp(d, name):
    r = d.p.r
    base = 3_800_000_000
    def ts():
        v = base + r.randint(-1000, 1000) * 0.5
        if r.random() < .5:
            return cst(d, "timestamp", repr(v), v)
        a = d.pick(lambda q: q in ("int32", "uint8", "int16", "double"))[0]
        return put(d, "To Time Stamp", [("number", a)], [("Time Stamp", "!timestamp")], lambda x: (checkts(float(x)),))[0]

    def checkts(x):
        if not math.isfinite(x) or abs(x) > 1e9 or x != x: raise Skip()
        return x
    vals = [ts() for _ in range(r.randint(2, 3))]
    for _ in range(r.randint(1, 4)):
        k = r.choice(["addnum", "subts", "subnum", "cmp", "todbl", "build", "maxmin"])
        x = r.choice(vals)
        if k in ("addnum", "subnum"):
            c = r.choice([0.5, -2.25, 100.0, 86400.0])
            y = d.const("double", c)[0]
            nm, o, f = ("Add", "x+y", lambda p, q: p + q) if k == "addnum" else ("Subtract", "x-y", lambda p, q: p - q)
            vals.append(put(d, nm, [("x", x), ("y", y)], [(o, "!timestamp")], lambda p, q, f=f: (f(p, q),))[0])
        elif k == "subts":
            y = r.choice(vals)
            d.node("Subtract", [("x", x), ("y", y)], [("x-y", "double")], lambda p, q: (p - q,))
        elif k == "cmp":
            y = r.choice(vals)
            nm = r.choice(list(CMP)); o, f = CMP[nm]
            d.node(nm, [("x", x), ("y", y)], [(o, "bool")], lambda p, q, f=f: (f(p, q),))
        elif k == "todbl":
            d.node("To Double Precision Float", [("number", x)], [("double precision float", "double")], lambda p: (p,))
        elif k == "build":
            y = r.choice(vals)
            a = put(d, "Build Array", [("element", x), ("element", y)], [("appended array", "!array{timestamp}")], lambda p, q: ([p, q],))[0]
            s = put(d, "Sort 1D Array", [("array", a)], [("sorted array", "!array{timestamp}")], lambda v: (sorted(v),))[0]
            d.node("To Double Precision Float", [("number", s)], [("double precision float", arr("double"))], lambda v: (v,))
        else:
            y = r.choice(vals)
            o = put(d, "Max & Min", [("x", x), ("y", y)], [("max(x,y)", "!timestamp"), ("min(x,y)", "!timestamp")], lambda p, q: (max(p, q), min(p, q)))
            vals += o
    for x in vals[-2:]:
        d.node("To Double Precision Float", [("number", x)], [("double precision float", "double")], lambda p: (p,))


# --- waveforms -----------------------------------------------------------------------------------
@op("Waveform")
def waveform(d, name):
    r = d.p.r
    y, _ = d.pick(lambda t: t == arr("double"))
    dt = d.const("double", r.choice([0.5, 1.0, 0.001]))[0]
    t0 = cst(d, "timestamp", "3800000000", 3800000000.0)
    w = put(d, "Build Waveform", [("waveform", ""), ("t0", t0), ("dt", dt), ("Y", y)], [("output waveform", "!doublewaveform")],
            lambda a, b, c: ((a, b, c),), ' fields="t0,dt,Y"')[0]
    for _ in range(r.randint(0, 3)):
        k = r.choice(["add", "mul", "addw", "neg", "abs", "sqr", "replace"])   # LabVIEW has no Sine of a waveform
        if k in ("add", "mul"):
            c = r.choice([0.5, 2.0, -3.0]); cn = d.const("double", c)[0]
            nm, o, f = ("Add", "x+y", lambda p, q: p + q) if k == "add" else ("Multiply", "x*y", lambda p, q: p * q)
            w = put(d, nm, [("x", w), ("y", cn)], [(o, "!doublewaveform")], lambda v, c, f=f: ((v[0], v[1], [f(p, c) for p in v[2]]),))[0]
        elif k == "addw":
            w = put(d, "Add", [("x", w), ("y", w)], [("x+y", "!doublewaveform")], lambda v, q: ((v[0], v[1], [p + s for p, s in zip(v[2], q[2])]),))[0]
        elif k == "replace":
            y2 = d.pick(lambda t: t == arr("double"))[0]
            w = put(d, "Build Waveform", [("waveform", w), ("Y", y2)], [("output waveform", "!doublewaveform")],
                    lambda v, q: ((v[0], v[1], q),), ' fields="Y"')[0]
        else:
            nm, o, f = {"neg": ("Negate", "-x", lambda p: -p), "abs": ("Absolute Value", "abs(x)", abs),
                        "sqr": ("Square", "x^2", lambda p: p * p)}[k]
            w = put(d, nm, [("x", w)], [(o, "!doublewaveform")], lambda v, f=f: ((v[0], v[1], [f(p) for p in v[2]]),))[0]
    t_, dt_, y_ = put(d, "Get Waveform Components", [("waveform", w)], [("t0", "!timestamp"), ("dt", "double"), ("Y", arr("double"))],
                      lambda v: (v[0], v[1], v[2]), ' fields="t0,dt,Y"')
    d.node("To Double Precision Float", [("number", t_)], [("double precision float", "double")], lambda p: (p,))
