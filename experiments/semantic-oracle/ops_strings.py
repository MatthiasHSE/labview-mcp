"""String, path and text functions, and constants holding the characters AIXML has to escape."""
import math, re, zlib
from xml.sax.saxutils import quoteattr
import generate
from generate import *

# --- literals -------------------------------------------------------------------------------------
# generate.lit writes a string as it is; a comma, a backslash or a bracket needs AIXML's \XX.
_lit, _default = generate.lit, generate.default


def estr(s, item):
    """One string or path literal. Spellings vary with the content: a backslash \\5C or doubled,
    ']' and ',' raw where a scalar allows it, a control character \\XX or a character reference."""
    h = zlib.crc32(s.encode("utf-8"))
    out = []
    for i, c in enumerate(s):
        if c == "\\": out.append("\\5C" if h & 1 else "\\\\")
        elif c == "," and (item or h & 2): out.append("\\2C")
        elif c == "]" and (item or h & 4): out.append("\\5D")
        elif c == '"' and item and i == 0: out.append("\\22")
        elif ord(c) < 32 and not h & 8: out.append("\\%02X" % ord(c))
        else: out.append(c)
    return "".join(out)


def lit(t, v, item=False):
    if t in ("string", "path"):
        if item and v == "" : return ""
        return estr(v, item)
    if is_a2(t): return "[%s]" % ",".join(lit(arr(t[1]), x, True) for x in v)
    if is_arr(t):
        if v == [""]: return '[""]'
        return "[%s]" % ",".join(lit(t[1], x, True) for x in v)
    if is_clu(t): return "[%s]" % ",".join(lit(x, y, True) for (_, x), y in zip(t[1], v))
    return _lit(t, v)


generate.lit = lit
generate.default = lambda t: "" if t == "path" else _default(t)

SPECIAL = ["a,b", "c:d", "[x]", "[", "]", "{}", "}{", "a\\b", "\\n", "\\00", 'say "hi"', '"q"', "tab\there", "line1\r\nline2",
           "x\ny", "é ä µ §", "Ünï ©°", " lead", "trail ", "a;b|c", "<&>", "100%", "\\", ",", '"', "", "  ", "\\2C", "a\\5Cb",
           "..", "a..c", "'", "a, b: c", "\t", "\r", "\n", "[1,2]", '",",', "end\\", "A", "Ab", "apple", "Zebra", "x y", "42"]
sstr = lambda r: r.choice(SPECIAL) if r.random() < .8 else "".join(r.choice(SPECIAL) for _ in range(2))
isstr = lambda t: t == "string"
ispath = lambda t: t == "path"


def const(d, t, v=None, control=None):
    return d.const(t, v, d.p.r.random() < .4 if control is None else control)


@op("Special string")
def special(d, name):
    r = d.p.r; how = r.choice(["scalar", "scalar", "array", "cluster", "clusters"])
    ct = ("clu", (("s", "string"), ("n", "int32"), ("t", arr("string"))))
    cv = lambda: (sstr(r), r.randint(0, 9), [sstr(r) for _ in range(r.randint(0, 3))])
    if how == "scalar": const(d, "string", sstr(r))
    elif how == "array": const(d, arr("string"), [sstr(r) for _ in range(r.randint(1, 4))])
    elif how == "cluster": const(d, ct, cv())
    else: const(d, arr(ct), [cv() for _ in range(r.randint(1, 3))])


# --- simple string functions ------------------------------------------------------------------------
def cased(c, x): return x if len(x) == 1 and x.encode("cp1252", "ignore") else c      # the station's code page has the capital of its last letter too
def up(s): return "".join("?" if c == "\xb5" else cased(c, c.upper()) for c in s)      # LabVIEW answers ? for the micro sign (measured)
def down(s): return "".join(cased(c, c.lower()) for c in s)


@op("To Upper Case array")
def casemap(d, name):
    a, t = d.pick(lambda t: t in ("string", arr("string")))
    nm, o, f = d.p.r.choice([("To Upper Case", "all upper case string", up), ("To Lower Case", "all lower case string", down)])
    d.node(nm, [("string", a)], [(o, t)], lambda x: ([f(v) for v in x] if is_arr(t) else f(x),))


@op("Rotate String")
def rotate(d, name):
    d.node(name, [("string", d.pick(isstr)[0])], [("first char last", "string")], lambda s: (s[1:] + s[:1],))


@op("Trim Whitespace")
def trim(d, name):
    r = d.p.r; a = d.pick(isstr)[0]
    if r.random() < .5: a = const(d, "string", r.choice([" ", "\t", "\r\n", " \n ", ""]) + sstr(r) + r.choice([" ", "\t\t", "\n", ""]))[0]
    target = r.choice(["Trim Whitespace.vi", "Trim Whitespace (string).vi"])
    where = r.choice([None, 0, 1, 2])
    u = d.p.new(); o = d.net("string"); d.p.maker[o] = name; d.p.used.append(name)
    how = ' adapt="true" instance="Trim Whitespace (string).vi"' if target == "Trim Whitespace.vi" else ""
    d.xml.append('<Call target="%s"%s inputs="string:%s" outputs="trimmed string:%s" uid="%d" uid_parent="%s"/>' % (target, how, a, o, u, d.uid))
    d.ops.append(lambda e: e.__setitem__(o, e[a].strip(" \t\r\n")))


@op("String To Byte Array")
def s2b(d, name):
    a = d.pick(isstr)[0]
    b = d.node(name, [("string", a)], [("unsigned byte array", arr("uint8"))], lambda s: (list(s.encode("cp1252")),))[0]
    if d.p.r.random() < .6:
        d.node("Byte Array To String", [("unsigned byte array", b)], [("string", "string")], lambda v: (bytes(v).decode("cp1252"),))


@op("Byte Array To String")
def b2s(d, name):
    r = d.p.r
    a = const(d, arr("uint8"), [r.choice([0, 9, 10, 13, 32, 34, 44, 65, 92, 93, 97, 233, 252, 255]) for _ in range(r.randint(0, 6))])[0]
    d.node(name, [("unsigned byte array", a)], [("string", "string")], lambda v: (bytes(v).decode("cp1252"),))


PATTERNS = [("a", "a"), ("[0-9]+", "[0-9]+"), ("b*", "b*"), (" +", " +"), ("^a", "^a"), ("b$", "b$"), (",", ","), ("\\.", "\\."),
            ("\\t", "\t"), ("\\\\", "\\\\"), ("[~a-z]+", "[^a-z]+"), ("x? y", "x? y"), (".", "."), ("\\[", "\\["), ("]", "\\]"),
            ("é", "é"), ("\\r\\n", "\r\n"), ("a.*b", "a.*b"), (":", ":"), ('"', '"')]


def mp(s, off, pat):
    # a leading ^ anchors at the OFFSET, not at the start of the string (LabVIEW 2026, seed 197017)
    at = re.compile(pat.lstrip("^"), re.DOTALL)
    m = (at.match if pat.startswith("^") else at.search)(s, off) if off < len(s) else None
    if not m or (off >= len(s) and off > 0): return s, "", "", -1
    return s[:m.start()], m.group(0), s[m.end():], m.end()


def word(d):
    if d.p.r.random() < .5: return d.pick(isstr)[0]
    return const(d, "string", "".join(sstr(d.p.r) for _ in range(d.p.r.randint(1, 3))))[0]


@op("Match Pattern")
def matchp(d, name):
    r = d.p.r; a = word(d); lv, py = r.choice(PATTERNS)
    if r.random() < .3: lv, py = "a|b", "a\\|b"
    pat = const(d, "string", lv)[0]
    off = r.choice([None, None, 0, 1, 2])
    ins = [("string", a), ("regular expression", pat)]
    if off is not None: ins.append(("offset (0)", const(d, "int32", off)[0]))
    d.node(name, ins, [("before substring", "string"), ("match substring", "string"), ("after substring", "string"), ("offset past match", "int32")],
           lambda s, p, o=0: mp(s, o, py))


@op("Match Regular Expression")
def mre(d, name):
    r = d.p.r; a = word(d)
    lv = r.choice(["a", "[0-9]+", "(a|b)+", "\\s+", "[,;:]", "\\\\", "\\[|\\]", "(\\d+)\\.?", '"', "é|ä", "^x", "y$", "a.b", "(?:ab)*c?"])
    pat = const(d, "string", lv)[0]
    u = d.p.new(); d.p.used.append(name)
    before, whole, after, off = [d.net(t) for t in ("string", "string", "string", "int32")]
    for n in (before, whole, after, off): d.p.maker[n] = name
    d.xml.append('<Call target="Match Regular Expression_Execute.vi" inputs="input string:%s,regular expression:%s" outputs="before match:%s,whole match:%s,after match:%s,whole match offset:%s" uid="%d" uid_parent="%s"/>'
                 % (a, pat, before, whole, after, off, u, d.uid))

    def run(e):
        s = e[a]
        if "\r" in s or "\n" in s: m = None if lv in ("y$", "a.b", "^x") else re.search(lv, s)
        else: m = re.search(lv, s)
        if ("\r" in s or "\n" in s) and lv in ("y$", "a.b", "^x"): raise Skip()
        if m is None: e[before], e[whole], e[after], e[off] = s, "", "", -1
        else: e[before], e[whole], e[after], e[off] = s[:m.start()], m.group(0), s[m.end():], m.end()   # "whole match offset" is the offset PAST the match
    d.ops.append(run)


def sar(s, find, rep, off, every, case):
    f = (lambda x: x) if case else down
    out, i, n, past = s[:off], off, 0, -1
    while True:
        k = f(s).find(f(find), i)
        if k < 0 or (n and not every): break
        out += s[i:k] + rep; past = len(out); i = k + len(find); n += 1
    return out + s[i:], n, past


@op("Search and Replace String")
def searchrep(d, name):
    r = d.p.r; a = word(d)
    find = const(d, "string", r.choice(["a", "A", "b", ",", "\\", " ", "]", '"', "é", "É", "ab", "\r\n", "\t", "x y", ".", "*"]))[0]
    rep = const(d, "string", r.choice(["", "X", "a", "aa", ",,", "\\\\", "[y]", "\n", "ü", "&", "$0"]))[0]
    every = r.choice([None, True, False]); case = r.choice([None, True, False]); off = r.choice([None, None, 0, 2])
    ins = [("input string", a), ("search string", find), ("replace string", rep)]
    if off is not None: ins.append(("offset", const(d, "int32", off)[0]))
    if every is not None: ins.append(("replace all?", const(d, "bool", every)[0]))
    if case is not None: ins.append(("case sensitive?", const(d, "bool", case)[0]))

    def f(s, q, p, *_):
        # measured: TRUE on the terminal AIXML calls "case sensitive?" IGNORES case
        res, n, past = sar(s, q, p, min(off or 0, len(s)), bool(every), case is not True)
        return res, n, past
    d.node(name, ins, [("result string", "string"), ("number of replacements", "int32"), ("offset past replacement", "int32")], f)


@op("Search/Split String")
def split_str(d, name):
    r = d.p.r; a = word(d)
    find = const(d, "string", r.choice(["a", ",", "\\", " ", "]", '"', "é", "ab", "\r\n", "\t", "zz"]))[0]
    off = r.choice([None, None, 0, 1, 3])
    ins = [("string", a), ("search string/char (-)", find)]
    if off is not None: ins.append(("offset (0)", const(d, "int32", off)[0]))

    def f(s, q, o=0):
        k = s.find(q, o)
        return (s, "", -1) if k < 0 else (s[:k], s[k:], k)
    d.node(name, ins, [("substring before match", "string"), ("match + rest of string", "string"), ("offset of match", "int32")], f)


@op("Replace Substring")
def repsub(d, name):
    r = d.p.r; a, b = word(d), d.pick(isstr)[0]
    off = r.choice([None, 0, 1, 2]); ln = r.choice([None, 0, 1, 2, 20])
    ins = [("string", a), ("substring", b)]
    if off is not None: ins.append(("offset", const(d, "int32", off)[0]))
    if ln is not None: ins.append(("length", const(d, "int32", ln)[0]))

    def f(s, sub, *_):
        o = off or 0
        if o > len(s): return s, ""
        n = len(sub) if ln is None else ln
        return s[:o] + sub + s[o + n:], s[o:o + n]
    d.node(name, ins, [("result string", "string"), ("replaced substring", "string")], f)


# --- spreadsheet strings ----------------------------------------------------------------------------
CELLS = ["a", "", "x y", "a,b", "c:d", "[x]", "a\\b", '"q"', "é µ", "100%", " lead", "|", ";"]
FMT = {"string": "%s", "int32": "%d", "double": "%.;%.3f"}


def show(t, v):
    if t == "string": return v
    return "%d" % v if t == "int32" else "%.3f" % v


@op("Array To Spreadsheet String")
def a2s(d, name):
    r = d.p.r; t = r.choice(["string", "string", "int32", "double"]); two_d = r.random() < .5
    delim = r.choice([None, ",", ";", "::", "|"])
    sep = "\t" if delim is None else delim
    cell = lambda: r.choice(CELLS) if t == "string" else r.randint(-99, 99) if t == "int32" else round(r.uniform(-9, 9), 3)
    if two_d:
        w = r.randint(1, 3); v = [[cell() for _ in range(w)] for _ in range(r.randint(1, 3))]; at = arr2(t)
    else:
        v = [cell() for _ in range(r.randint(1, 4))]; at = arr(t)
    a = const(d, at, v)[0]
    fmt = const(d, "string", FMT[t])[0]
    ins = [("format string", fmt), ("array", a)]
    if delim is not None: ins.append(("delimiter (Tab)", const(d, "string", delim)[0]))

    def f(_, x, *__):
        rows = x if two_d else [x]
        return ("".join(sep.join(show(t, c) for c in q) + "\r\n" for q in rows),)
    s = d.node(name, ins, [("spreadsheet string", "string")], f)[0]
    clean = t != "string" or not any(sep in c for q in (v if two_d else [v]) for c in q)
    if clean and r.random() < .7:
        ins = [("format string", fmt), ("spreadsheet string", s), ("array type (2D Dbl)", const(d, at, [], False)[0])]
        if delim is not None: ins.append(("delimiter (Tab)", const(d, "string", delim)[0]))
        if t == "string" and two_d and len(v[0]) == 1 and any(q == [""] for q in v): return
        if t == "string" and not two_d and v == [""]: return
        d.node("Spreadsheet String To Array", ins, [("array", at)], lambda *_: (v,))


@op("Spreadsheet String To Array")
def s2a(d, name):
    r = d.p.r; sep = r.choice([",", ";", "\t"]); two_d = r.random() < .6
    rows = [[r.choice(["a", "", "bb", "12", "-3", "x y", "é", "7.5", " 8"]) for _ in range(r.randint(1, 4))] for _ in range(r.randint(1, 3) if two_d else 1)]
    eol = r.choice(["\r\n", "\n", "\r"]); tail = r.choice([eol, eol, ""])
    text = eol.join(sep.join(q) for q in rows) + tail
    if not text.strip("\r\n") or rows[-1] == [""]: raise Skip()
    t = r.choice(["string", "int32"])
    at = (arr2 if two_d else arr)(t)
    ins = [("format string", const(d, "string", FMT[t])[0]), ("spreadsheet string", const(d, "string", text)[0]),
           ("array type (2D Dbl)", const(d, at, [], False)[0]), ("delimiter (Tab)", const(d, "string", sep)[0])]

    def cv(c):
        if t == "string": return c
        m = re.match(r"\s*([+-]?\d+)", c)
        return int(m.group(1)) if m else 0
    w = max(len(q) for q in rows)
    grid = [[cv(c) for c in q] + [default(t)] * (w - len(q)) for q in rows]
    d.node(name, ins, [("array", at)], lambda *_: (grid if two_d else grid[0],))


# --- numbers and text -------------------------------------------------------------------------------
TOSTR = {"Number To Decimal String": ("decimal integer string", 10), "Number To Hexadecimal String": ("hex integer string", 16),
         "Number To Octal String": ("octal integer string", 8)}


def base_str(t, v, base):
    if base == 10: return str(v)
    u = v & ((1 << INTS[t][0]) - 1)
    return ("%X" if base == 16 else "%o") % u


@op("Number To Base String")
def n2b(d, name):
    r = d.p.r; a, t = d.pick(lambda t: scalar_of(t) in INTS)
    nm = r.choice(list(TOSTR)); o, base = TOSTR[nm]; u = scalar_of(t)
    ins = [("number", a)]
    width = r.choice([None, None, 0, 4, 12])
    if width is not None: ins.append(("width (-)", const(d, "int32", width)[0]))

    def g(v):
        s = base_str(u, v, base)
        return s.rjust(width or 0, " " if base == 10 else "0")
    d.node(nm, ins, [(o, arr("string") if is_arr(t) else "string")], lambda x, *_: ([g(v) for v in x] if is_arr(t) else g(x),))


@op("Number To Fractional String")
def n2f(d, name):
    r = d.p.r; a, t = d.pick(lambda t: scalar_of(t) == "double" or scalar_of(t) == "int32")
    nm, o = r.choice([("Number To Fractional String", "F-format string"), ("Number To Exponential String", "E-format string")])
    prec = r.choice([None, 0, 1, 3, 6]); width = r.choice([None, None, 12])
    ins = [("number", a), ("use system decimal point (T)", const(d, "bool", False)[0])]
    if prec is not None: ins.append(("precision (6)", const(d, "int32", prec)[0]))
    if width is not None: ins.append(("width (-)", const(d, "int32", width)[0]))
    p = 6 if prec is None else prec

    def g(v):
        if v != v: return "NaN".rjust(width or 0)
        if v in (math.inf, -math.inf): return ("Inf" if v > 0 else "-Inf").rjust(width or 0)
        if nm[10] == "F": s = "%.*f" % (p, v)
        else:
            m, e = ("%.*E" % (p, v)).split("E"); s = "%sE%+d" % (m, int(e))
        return s.rjust(width or 0)
    d.node(nm, ins, [(o, arr("string") if is_arr(t) else "string")], lambda x, *_: ([g(v) for v in x] if is_arr(t) else g(x),))


PARSE = {"Decimal String To Number": ("int32", r" *([+-]?)(\d+)", 10),
         "Hexadecimal String To Number": ("uint32", r" *([+-]?)([0-9A-Fa-f]+)", 16),
         "Octal String To Number": ("uint32", r" *([+-]?)([0-7]+)", 8)}
NUMTEXT = ["42", " 42", "-7x", "+5", "12.9", "1F", "ff", "", "abc", "99999999999", "0x1F", "777", "8", "\t3", "007", "-0", "12,5", "4 5"]


@op("Decimal String To Number")
def s2n(d, name):
    r = d.p.r; nm = r.choice(list(PARSE)); t, rx, base = PARSE[nm]
    wired = r.random() < .6
    if wired: t = r.choice(["int32", "int16", "uint8", "int64", "uint32"])
    s = const(d, "string", r.choice(NUMTEXT))[0]
    ins = [("string", s)]
    off = r.choice([None, None, 1, 2])
    if off is not None: ins.append(("offset", const(d, "int32", off)[0]))
    dflt = 0
    if wired:
        dflt = d.p.value(t)
        ins.append(("default (0L)" if base == 10 else "default (0uL)", const(d, t, dflt)[0]))

    def f(x, *_):
        o = off or 0
        m = re.compile(rx).match(x, o) if o <= len(x) else None
        bits, sg = INTS[t]
        if not m or m.group(1) and not sg: return dflt, o      # a sign is read into a signed number only (measured, uint64 apart)
        v = int(m.group(1) + m.group(2), base)
        lo, hi = (-(1 << bits - 1), (1 << bits - 1) - 1) if sg else (0, (1 << bits) - 1)
        if not lo <= v <= hi: v = max(lo, min(hi, v))
        return v, m.end()
    d.node(nm, ins, [("number", t), ("offset past number", "int32")], f)


@op("Fract/Exp String To Number")
def s2f(d, name):
    r = d.p.r
    s = const(d, "string", r.choice(["3.5", "-2.25e2", " 7", "1e", "abc", ".5", "5.", "+1.5E-3x", "12,5", "", "1e+3", "-0.0", "00.25", "2.5.1"]))[0]
    dflt = r.choice([None, 1.5])
    ins = [("string", s), ("use system decimal point (T)", const(d, "bool", False)[0])]
    if dflt is not None: ins.append(("default (0 dbl)", const(d, "double", dflt)[0]))

    def f(x, *_):
        m = re.match(r" *([+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?)", x)
        if not m: return dflt or 0.0, 0
        return float(m.group(1)), m.end()
    d.node(name, ins, [("number", "double"), ("offset past number", "int32")], f)


SPECS = {"int": ["%d", "%5d", "%-5d", "%05d", "%+d", "%x", "%X", "%o", "%b", "%08x", "%.2f", "%.3e"],
         "string": ["%s", "%6s", "%-6s", "%.2s", "%-4.1s"],
         "double": ["%.3f", "%.0f", "%12.4f", "%-10.2f", "%+.2f", "%010.3f", "%d", "%.2e", "%s"]}


def pyfmt(spec, t, v):
    k = spec[-1]
    if t in INTS:
        if k in "xXob":
            u = v & ((1 << INTS[t][0]) - 1)
            digits = format(u, {"x": "X"}.get(k, k))   # LabVIEW writes %x in capitals too
            flags = spec[1:-1]
            if flags.startswith("0"): return digits.zfill(int(flags))
            return (spec[:-1] + "s") % digits
        if k in "fe": v = float(v)
    s = spec % v
    if k == "e": s = re.sub(r"e([+-])0*(\d)", r"E\1\2", s)    # a capital E, whatever the format says
    return s


@op("Format Into String wide")
def fiswide(d, name):
    r = d.p.r
    n = [d.pick(lambda t: t in INTS or t == "string" or t == "double") for _ in range(r.randint(1, 4))]
    specs = []
    for _, t in n:
        s = r.choice(SPECS["int" if t in INTS else t])
        if s == "%s" and t == "double": s = "%.3f"
        specs.append(s)
    seps = [r.choice(["", " ", "|", ",", ": ", "%%", "[", "]", '"', " é ", "\r\n", "\t", "=", ";"]) for _ in range(len(n) + 1)]
    fmt = "%.;" + seps[0] + "".join(s + q for s, q in zip(specs, seps[1:]))
    fm = const(d, "string", fmt)[0]
    ini = d.pick(isstr)[0] if r.random() < .5 else None
    ins = [("format string", fm)] + ([("initial string", ini)] if ini else []) + [("input %d" % (i + 1), x) for i, (x, _) in enumerate(n)]

    def f(*v):
        vals = v[2 if ini else 1:]
        if any(isinstance(x, float) and (not math.isfinite(x) or abs(x) > 1e15) for x in vals): raise Skip()
        q = [x.replace("%%", "%") for x in seps]
        out = q[0]
        for s, (_, t), x, sp in zip(specs, n, vals, q[1:]):
            if s[-1] == "d" and t == "double": x = round(x)
            out += pyfmt(s, t, x) + sp
        return ((v[1] if ini else "") + out,)
    d.node("Format Into String", ins, [("resulting string", "string")], f)


@op("Scan From String")
def scan(d, name):
    r = d.p.r
    kinds = [r.choice(["int32", "double", "string", "int16", "uint32", "hex"]) for _ in range(r.randint(1, 4))]
    lead = r.choice(["", "", "> ", "v=", "[", "a,"])
    text, specs, vals, types = lead, "", [], []
    for i, k in enumerate(kinds):
        if k == "double": v = round(r.uniform(-500, 500), 3); s, spec, t = "%.3f" % v, "%f", "double"
        elif k == "string": v = r.choice(["a", "Zebra", "q_1", "é", "x,y", "[1]", "a\\b", '"q"', "c:d"]); s, spec, t = v, "%s", "string"
        elif k == "hex": v = r.randint(0, 65535); s, spec, t = "%X" % v, "%x", "int32"
        else:
            v = r.randint(0, 999) if k == "uint32" else r.randint(-999, 999); s, spec, t = str(v), "%d", k
        sep = r.choice([" ", " "] + ([] if k == "string" else [";", "|", ", ", " : "])) if i < len(kinds) - 1 else ""
        text += s + sep; specs += spec + sep; vals.append(v); types.append(t)
    bad = r.random() < .2 and not (kinds[0] == "string" and not lead)      # a leading %s reads the # too (s199155)
    rest = r.choice(["", "", " tail", " 9 9", "\r\nnext"])
    text += rest
    fmt = "%.;" + lead + specs
    if bad: text = "#" + text
    off = 0
    if r.random() < .3:
        pre = r.choice(["..", "7 ", "ab"]); text = pre + text; off = len(pre)
    ins = [("input string", const(d, "string", text)[0]), ("format string", const(d, "string", fmt)[0])]
    if off: ins.append(("initial scan location", const(d, "int32", off)[0]))
    dfl = [d.p.value(t) for t in types]
    ins += [("default value %d" % (i + 1), const(d, t, v)[0]) for i, (t, v) in enumerate(zip(types, dfl))]
    outs = [("remaining string", "string"), ("offset past scan", "int32")] + [("output %d" % (i + 1), t) for i, t in enumerate(types)]

    def f(s, *_):
        if bad: return tuple([s[off:], off] + dfl)
        return tuple([rest, len(s) - len(rest)] + vals)
    d.node(name, ins, outs, f)


@op("Format Value")
def fmtval(d, name):
    r = d.p.r; a, t = d.pick(lambda t: t in INTS or t == "double")
    spec = r.choice(["%d", "%05d", "%x"] if t in INTS else ["%.3f", "%10.2f"])
    fm = const(d, "string", "%.;" + spec)[0]; s = d.pick(isstr)[0]

    def f(v, _, x):
        if isinstance(v, float) and (not math.isfinite(v) or abs(v) > 1e15): raise Skip()
        return (x + pyfmt(spec, t, v),)
    d.node(name, [("value (0)", a), ("format string", fm), ('string ("")', s)], [("output string", "string")], f)


# --- paths ------------------------------------------------------------------------------------------
PARTNAMES = ["data", "x.txt", "a b", "c,d", "file[1].dat", "é_µ", "Program Files", "sub", "{v}", "a;b", "100%"]


def pstr(comps, rel):
    if not comps: return ""
    c = list(comps)
    if not rel:
        return c[0] + ":" + ("".join("\\" + x for x in c[1:]) or "\\")   # a bare drive is `D:\`
    return "\\".join(c)


def parts(p):
    """path text -> (components, relative)"""
    if p == "": return [], True
    c = p.split("\\")
    if c[-1] == "" and len(c) > 1: c = c[:-1]
    if len(c[0]) == 2 and c[0][1] == ":": return [c[0][0]] + c[1:], False
    return c, True


def pval(r, rel=None):
    rel = r.random() < .4 if rel is None else rel
    c = [r.choice(PARTNAMES) for _ in range(r.randint(1, 3))]
    return pstr(c if rel else [r.choice("CD")] + c, rel)


def a_path(d, rel=None):
    got = [n for n, t in d.nets if t == "path"]
    if got and d.p.r.random() < .6 and rel is None: return d.p.r.choice(got)
    return const(d, "path", pval(d.p.r, rel))[0]


@op("Build Path")
def bpath(d, name):
    r = d.p.r; base = a_path(d)
    if r.random() < .5: tail = a_path(d, True)
    else: tail = const(d, "string", pval(r, True))[0]
    d.node(name, [("base path", base), ("name or relative path", tail)], [("appended path", "path")],
           lambda b, n: (pstr(parts(b)[0] + parts(n)[0], parts(b)[1]) if b else n,))


@op("Strip Path")
def spath(d, name):
    def f(p):
        c, rel = parts(p)
        if not c: raise Skip()
        if rel and len(c) == 1: raise Skip()   # an empty relative path reads back as "."
        return pstr(c[:-1], rel), c[-1]
    d.node(name, [("path", a_path(d))], [("stripped path", "path"), ("name", "string")], f)


@op("Path To Array Of Strings")
def p2a(d, name):
    a = a_path(d)
    arrn, rel = d.node("Path to Array of Strings", [("path", a)], [("array of strings", arr("string")), ("relative", "bool")],
                       lambda p: (parts(p)[0], parts(p)[1]) if p else (_ for _ in ()).throw(Skip()))
    if d.p.r.random() < .5:
        d.node("Array of Strings to Path", [("array of strings", arrn), ("relative", rel)], [("path", "path")], lambda c, q: (pstr(c, q),))


@op("Path To String")
def p2s(d, name):
    r = d.p.r
    if r.random() < .5:
        d.node("Path To String", [("path", a_path(d))], [("string", "string")], lambda p: (p,))
    else:
        v = r.choice([pval(r), pval(r), "", pval(r) + "\\", "C:", "a,b\\[c]"])
        p = d.node("String To Path", [("string", const(d, "string", v)[0])], [("path", "path")], lambda s: (pstr(*parts(s)),))[0]
        if r.random() < .5: d.node("Path To String", [("path", p)], [("string", "string")], lambda x: (x,))


@op("Path compare")
def pcmp(d, name):
    a = a_path(d); b = a if d.p.r.random() < .3 else a_path(d)
    nm = d.p.r.choice(["Equal?", "Not Equal?", "Empty String/Path?"])
    if nm == "Empty String/Path?": d.node(nm, [("string/path", a)], [("empty?", "bool")], lambda x: (not x,))
    else: d.node(nm, [("x", a), ("y", b)], [(CMP[nm][0], "bool")], lambda x, y: (CMP[nm][1](x, y),))


@op("String Case")
def strcase(d, name):
    r, u = d.p.r, d.p.new()
    pool = ["a", "a,b", "c:d", "[x]", "a\\b", 'say "hi"', "tab\there", "é", "..", "a..c", " lead", "1, 2", "Default", "", "x y", "100%", "'", '"']
    w = r.sample(pool, r.randint(2, 4))
    if r.random() < .7: s = const(d, "string", r.choice(w + ["zz"]))[0]
    else: s = d.pick(isstr)[0]
    frames = w + [None]
    xml, bodies = [], []
    on = d.net("int32"); d.p.maker[on] = "String Case tunnel"
    for k, lab in enumerate(frames):
        f = d.p.new(); b = Diagram(d.p, str(f), d.depth + 1); c = b.const("int32", k)[0]
        b.xml.append('<Tunnel _id="Out1" inputs="value:%s" uid="%d" uid_parent="%d"/>' % (c, d.p.new(), f))
        # as the reader spells a case string: backslash doubled, comma and control characters \XX, a quote raw
        sel = "Default" if lab is None else '"%s"' % "".join("\\\\" if x == "\\" else "\\%02X" % ord(x) if ord(x) < 32 or x == "," else x for x in lab)
        xml.append('<CaseFrame selector=%s selectout="" uid="%d" uid_parent="%d">%s</CaseFrame>' % (quoteattr(sel), f, u, "\n".join(b.xml)))
    xml.append('<Tunnel _id="Out1" outputs="value:%s" uid="%d" uid_parent="%d"/>' % (on, d.p.new(), u))
    d.xml.append('<Structure _name="Case Structure" selectin="%s" uid="%d" uid_parent="%s">%s</Structure>' % (s, u, d.uid, "\n".join(xml)))
    d.p.used.append(name)
    d.ops.append(lambda e: e.__setitem__(on, w.index(e[s]) if e[s] in w else len(w)))

