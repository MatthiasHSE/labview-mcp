"""File I/O: every program writes its own files and reads them back, so every value is determined.

The files go to %ORACLE_FILES_DIR% (one set per seed and operation); without that variable these
operations do not exist, so a run without it touches no file. A session is ordered by its error wire.
"""
import os, struct
from xml.sax.saxutils import quoteattr
from generate import *

DIR = os.environ.get("ORACLE_FILES_DIR")
ERR = "error in (no error)"
OPEN = "uint16{open,replace,create,open or create,replace or create,replace or create with confirmation}"
ACCESS = "uint16{read/write,read-only,write-only}"
ORDER = "uint16{big-endian\\2C network order,native\\2C host order,little-endian}"
FROM = "uint16{start,end,current}"
TDMSOPEN = "uint16{open,open or create,create or replace,create,open (read-only)}"


def k(d, t, v):
    """A constant of this session only: no indicator, and no other operation picks it. `t` is a type of
    generate.py, or an AIXML type string whose value is given as AIXML spells it (path, enum)."""
    u = d.p.new(); n = "%d.v" % u
    raw_text = isinstance(t, str) and (t == "path" or t.startswith("uint16{"))
    enc = lambda x: x.replace("\\", "\\5C").replace(",", "\\2C")
    if raw_text: value = v
    elif t == "string": value = enc(v)
    else: value = lit(t, v)
    d.xml.append('<Constant _name="f%d" type=%s uid="%d" uid_parent="%s" value=%s outputs="value:%s"/>' % (
        u, quoteattr(t if isinstance(t, str) else spell(t)), u, d.uid, quoteattr(value), n))
    d.ops.append(lambda e, n=n, v=v: e.__setitem__(n, v))
    return n


def element(d, tag, attr, ins, outs, fn, extra=""):
    what = attr.split('"')[1]
    u = d.p.new(); d.p.used.append(what); on = []
    for _, t, use in outs:
        n = d.net(t) if use == "show" else "%d.v" % d.p.new() if use else ""
        if use == "show": d.p.maker[n] = what
        on.append(n)
    d.xml.append('<%s %s%s inputs=%s outputs=%s uid="%d" uid_parent="%s"/>' % (
        tag, attr, extra, quoteattr(",".join("%s:%s" % (esc(a), n) for a, n in ins)),
        quoteattr(",".join("%s:%s" % (esc(a), n) for (a, _, _), n in zip(outs, on))), u, d.uid))
    src = [n for _, n in ins if n]

    def run(e):
        for n, v in zip(on, fn(*[e[s] for s in src])):
            if n: e[n] = v
    d.ops.append(run)
    return on


def node(d, name, ins, outs, fn, extra=""):
    return element(d, "Node", "_name=%s" % quoteattr(name), ins, outs, fn, extra)


def call(d, vi, ins, outs, fn):
    return element(d, "Call", "target=%s" % quoteattr(vi), ins, outs, fn)


def code(d, err, value=0):
    """The code of an error wire, unbundled into an indicator. `value` may be a function, read at run time."""
    node(d, "Unbundle By Name", [("input cluster", err)], [("code", "int32", "show")],
         lambda *_: (value() if callable(value) else value,), ' fields="code"')


def reset(d, state, **start):
    """A session inside a loop starts over each time: the file is created again."""
    d.ops.append(lambda e: state.update({k: type(v)(v) for k, v in start.items()}))


def path(d, suffix, ext):
    if not DIR: raise Skip()
    p = os.path.join(DIR, "s%d_%s%s.%s" % (d.p.seed, suffix, d.p.new(), ext))
    return p, k(d, "path", p.replace("\\", "\\5C"))


def openf(d, p_net, op=4, err="", access=None, value=0):
    ins = [("operation (0\\3Aopen)", k(d, OPEN, str(op))), ("file path (use dialog)", p_net)]
    if access is not None: ins.append(("access (0\\3Aread/write)", k(d, ACCESS, str(access))))
    if err: ins.append(("error in", err))
    _, ref, e = node(d, "Open/Create/Replace File", ins, [("cancelled", None, ""), ("refnum out", None, "wire"), ("error out", None, "wire")], lambda *_: (False, None, value))
    return ref, e


def closef(d, ref, err, path_out=False):
    """With path_out also the path, so that a read of the closed file depends on the close."""
    p, e = node(d, "Close File", [("refnum", ref), ("error in", err)], [("path", None, "wire" if path_out else ""), ("error out", None, "wire")], lambda *_: (None, 0))
    return (p, e) if path_out else e


def size_of(d, file, err, F):
    size, ref, e = node(d, "Get File Size", [("file", file), ("error in", err)],
                        [("size (in bytes)", "int64", "show"), ("refnum out", None, "wire"), ("error out", None, "wire")], lambda *_: (len(F["b"]), None, 0))
    return ref, e


# --- text ---------------------------------------------------------------------------------------
TEXTS = ["", "a", "hello", "x y", "line1\nline2", "\n", "a\nb\nc\n", "12.5;7", "tab\there", "Zebra_" * 20]
crlf = lambda s: s.replace("\n", "\r\n")


@op("Text File")
def textfile(d, name):
    r = d.p.r; _, p = path(d, "t", "txt"); F = {}
    reset(d, F, b=b"", pos=0, code=0)
    ref, err = openf(d, p)

    def text():
        if r.random() < .3: return d.pick(lambda t: t == "string")[0]
        return d.const("string", r.choice(TEXTS))[0]

    for _ in range(r.randint(2, 7)):
        a = r.choice(["write"] * 4 + ["pos", "getpos", "size", "setsize", "read", "readn", "flush"])
        if a == "write":
            conv_ = r.random() < .5

            def w(s, *_, conv_=conv_):
                data = (crlf(s) if conv_ else s).encode()
                b = F["b"]; i = F["pos"]; F["b"] = b[:i] + data + b[i + len(data):]; F["pos"] = i + len(data); return None, False, 0
            _, _, err = node(d, "Write to Text File", [("text", text()), ("file (use dialog)", ref), ("error in", err)],
                             [("refnum out", None, ""), ("cancelled", None, ""), ("error out", None, "wire")], w, ' convertEol="true"' if conv_ else "")
        elif a == "pos":
            how = r.randint(0, 2); want = r.randint(0, 12)   # clipped to the file at run time

            def off(F_, how=how, want=want):
                n = len(F_["b"]); base = [0, n, F_["pos"]][how]; target = min(want, n)
                return target - base
            # the offset depends on the file so far: write it as one fixed seek from start unless the model is static
            if how == 0:
                o = k(d, "int64", want)

                def seek(o_, *_):
                    if o_ > len(F["b"]): raise Skip()
                    F["pos"] = o_; return None, 0
            else:
                o = k(d, "int64", -want if how == 1 else want % 3)

                def seek(o_, *_, how=how):
                    t = (len(F["b"]) if how == 1 else F["pos"]) + o_
                    if not 0 <= t <= len(F["b"]): raise Skip()
                    F["pos"] = t; return None, 0
            _, err = node(d, "Set File Position", [("refnum", ref), ("from (0\\3Astart)", k(d, FROM, str(how))), ("offset (in bytes) (0)", o), ("error in", err)],
                          [("refnum out", None, ""), ("error out", None, "wire")], lambda _r, _f, o_, *_x, seek=seek: seek(o_))
        elif a == "getpos":
            _, _, err = node(d, "Get File Position", [("refnum", ref), ("error in", err)],
                             [("offset (in bytes)", "int64", "show"), ("refnum out", None, ""), ("error out", None, "wire")], lambda *_: (F["pos"], None, 0))
        elif a == "size":
            _, err = size_of(d, ref, err, F)
        elif a == "setsize":
            n = k(d, "int64", r.randint(0, 6))

            def cut(_r, n_, *_):
                if n_ > len(F["b"]): raise Skip()
                F["b"] = F["b"][:n_]; F["pos"] = min(F["pos"], n_); return None, 0
            _, err = node(d, "Set File Size", [("file", ref), ("size (in bytes)", n), ("error in", err)],
                          [("refnum out", None, ""), ("error out", None, "wire")], cut)
        elif a == "flush":
            _, err = node(d, "Flush File", [("refnum", ref), ("error in", err)], [("refnum out", None, ""), ("error out", None, "wire")], lambda *_: (None, 0))
        else:
            cnt = r.randint(0, 9) if a == "readn" else None
            ins = [("file (use dialog)", ref), ("error in", err)] + ([("count", k(d, "int32", cnt))] if a == "readn" else [])

            def rd(_r, _e, *c):
                b = F["b"][F["pos"]:]; n = c[0] if c else len(b)
                got = b[:n]; F["pos"] += len(got); F["code"] = 4 if c and len(got) < n else 0
                return got.decode(), None, False, F["code"]
            _, _, _, err = node(d, "Read from Text File", ins,
                                [("text", "string", "show"), ("refnum out", None, ""), ("cancelled", None, ""), ("error out", None, "wire")], rd)
            code(d, err, lambda: F["code"])
            break            # reading past the end is an error, which would skip the rest
    p, err = closef(d, ref, err, True)      # Close File closes even with an error on its input, and passes it on
    code(d, err, lambda: F["code"])
    # read the whole file back through its path, whole or by lines
    lines = r.random() < .5
    if lines:
        cnt = k(d, "int32", -1)

        def rl(_p, _c, *_):
            s = F["b"].decode().replace("\r\n", "\n")
            parts = s.split("\n")
            if parts and parts[-1] == "": parts.pop()
            return parts, 0
        node(d, "Read from Text File", [("file (use dialog)", p), ("count", cnt)],
             [("text", arr("string"), "show"), ("error out", None, "")], rl, ' convertEol="true" readLines="true"')
    else:
        conv_ = r.random() < .5
        node(d, "Read from Text File", [("file (use dialog)", p)], [("text", "string", "show"), ("error out", None, "")],
             lambda *_, conv_=conv_: (F["b"].decode().replace("\r\n", "\n") if conv_ else F["b"].decode(), 0), ' convertEol="true"' if conv_ else "")


# --- binary -------------------------------------------------------------------------------------
def pack(t, v, big, prefix):
    e = ">" if big else "<"
    if is_a2(t):
        rows = len(v); cols = len(v[0]) if v else 0
        return struct.pack(e + "ii", rows, cols) + b"".join(pack(t[1], x, big, True) for row in v for x in row)
    if is_arr(t):
        return (struct.pack(e + "i", len(v)) if prefix else b"") + b"".join(pack(t[1], x, big, True) for x in v)
    if is_clu(t): return b"".join(pack(x, y, big, True) for (_, x), y in zip(t[1], v))
    if t == "string": return (struct.pack(e + "i", len(v)) if prefix else b"") + v.encode()
    if t == "bool": return b"\x01" if v else b"\x00"
    if t == "double": return struct.pack(e + "d", v)
    if t == "single": return struct.pack(e + "f", v)
    bits, sg = INTS[t]
    c = {8: "b", 16: "h", 32: "i", 64: "q"}[bits]
    return struct.pack(e + (c if sg else c.upper()), v)


def unpack(t, b, i, big, count_known=None):
    """(value, next position). The data was written by pack with prefixes."""
    e = ">" if big else "<"

    def num(c, i):
        n = struct.calcsize(e + c)
        return struct.unpack(e + c, b[i:i + n])[0], i + n
    if is_a2(t):
        rows, i = num("i", i); cols, i = num("i", i); out = []
        for _ in range(rows):
            row = []
            for _ in range(cols):
                x, i = unpack(t[1], b, i, big); row.append(x)
            out.append(row)
        return out, i
    if is_arr(t):
        n, i = num("i", i) if count_known is None else (count_known, i); out = []
        for _ in range(n):
            x, i = unpack(t[1], b, i, big); out.append(x)
        return out, i
    if is_clu(t):
        out = []
        for _, x in t[1]:
            y, i = unpack(x, b, i, big); out.append(y)
        return tuple(out), i
    if t == "string":
        n, i = num("i", i); return b[i:i + n].decode(), i + n
    if t == "bool": return b[i] != 0, i + 1
    if t == "double": return num("d", i)
    if t == "single": return num("f", i)
    bits, sg = INTS[t]
    c = {8: "b", 16: "h", 32: "i", 64: "q"}[bits]
    return num(c if sg else c.upper(), i)


@op("Binary File")
def binfile(d, name):
    r = d.p.r; _, p = path(d, "b", "bin"); F = {}
    reset(d, F, b=b"", pos=0)
    ref, err = openf(d, p)
    order = r.choice([None, 0, 1, 2]); big = order in (None, 0)
    on = None if order is None else k(d, ORDER, str(order))
    oi = [("byte order (0\\3Abig-endian\\2C network order)", on)] if on else []
    items = []
    for _ in range(r.randint(1, 4)):
        n, t = d.pick(lambda t: True)
        raw_array = is_arr(t) and r.random() < .35   # no size prefix: read back with a count
        def w(v, *a, t=t, raw_array=raw_array):
            data = pack(t, v, big, not raw_array); b = F["b"]; i = F["pos"]; F["b"] = b[:i] + data + b[i + len(data):]; F["pos"] = i + len(data)
            return None, False, 0
        ins = [("data", n), ("file (use dialog)", ref), ("error in", err)] + oi
        if raw_array: ins.append(("prepend array or string size? (T)", k(d, "bool", False)))
        _, _, err = node(d, "Write to Binary File", ins, [("refnum out", None, ""), ("cancelled", None, ""), ("error out", None, "wire")], w)
        items.append((n, t, raw_array))
    _, err = size_of(d, ref, err, F)
    z = k(d, "int64", 0)
    _, err = node(d, "Set File Position", [("refnum", ref), ("from (0\\3Astart)", k(d, FROM, "0")), ("offset (in bytes) (0)", z), ("error in", err)],
                  [("refnum out", None, ""), ("error out", None, "wire")], lambda *_: (F.__setitem__("pos", 0), None, 0)[1:])
    lens = []
    for n, t, raw_array in items:
        if raw_array:
            # the count is the array's length: ask the model's own net for it
            cn = d.node("Array Size", [("array", n)], [("size(s)", "int32")], lambda x: (len(x),))[0]
            sample = d.const(t[1])[0]
            ins = [("file (use dialog)", ref), ("error in", err), ("data type", sample), ("count", cn)] + oi

            def rc(_r, _e, _s, c, *a, t=t):
                v, F["pos"] = unpack(t, F["b"], F["pos"], big, c)
                return v, None, False, 0
            out = t
        else:
            ins = [("file (use dialog)", ref), ("error in", err), ("data type", n)] + oi

            def rc(_r, _e, _s, *a, t=t):
                v, F["pos"] = unpack(t, F["b"], F["pos"], big)
                return v, None, False, 0
            out = t
        _, _, _, err = node(d, "Read from Binary File", ins, [("data", out, "show"), ("refnum out", None, ""), ("cancelled", None, ""), ("error out", None, "wire")], rc)
    code(d, err)
    end = 0
    if r.random() < .6:       # one read past the end: error 4, the data is the type's default
        t = r.choice(["int32", "double", "bool", "string", "int16"])
        sample = d.const(t)[0]
        _, _, _, err = node(d, "Read from Binary File", [("file (use dialog)", ref), ("error in", err), ("data type", sample)],
                            [("data", t, "show"), ("refnum out", None, ""), ("cancelled", None, ""), ("error out", None, "wire")], lambda *_: (default(t), None, False, 4))
        code(d, err, value=4); end = 4
    err = closef(d, ref, err)
    code(d, err, end)


# --- the file system ----------------------------------------------------------------------------
@op("File Lifecycle")
def lifecycle(d, name):
    r = d.p.r; _, p = path(d, "l", "tmp"); F = {}
    reset(d, F, b=b"", exists=False)
    ref, err = openf(d, p)
    s = d.const("string", r.choice(TEXTS))[0]
    _, _, err = node(d, "Write to Text File", [("text", s), ("file (use dialog)", ref), ("error in", err)],
                     [("refnum out", None, ""), ("cancelled", None, ""), ("error out", None, "wire")],
                     lambda v, *_: (F.update(b=v.encode(), exists=True), None, False, 0)[1:])
    err = closef(d, ref, err)

    def exists(e):
        _, x = call(d, "Check if File or Folder Exists.vi", [("path", p), (ERR, e)],
                    [("file or folder exists?", "bool", "show"), ("error out", None, "wire")], lambda *_: (F["exists"], 0))
        return x
    err = exists(err)
    if r.random() < .5:
        _, _, err = node(d, "Get File Size", [("file", p), ("error in", err)],
                         [("size (in bytes)", "int64", "show"), ("refnum out", None, ""), ("error out", None, "wire")], lambda *_: (len(F["b"]), None, 0))
    _, err = node(d, "Delete", [("path (use dialog)", p), ("error in", err)],
                  [("deleted path", None, ""), ("error out", None, "wire")], lambda *_: (F.__setitem__("exists", False), None, 0)[1:])
    err = exists(err)
    code(d, err)
    which = r.choice(["delete", "open", "read", "size"])     # the same file, now missing
    if which == "delete":
        _, e = node(d, "Delete", [("path (use dialog)", p), ("error in", err)], [("deleted path", None, ""), ("error out", None, "wire")], lambda *_: (None, 7))
    elif which == "open":
        _, e = openf(d, p, op=0, err=err, access=r.choice([None, 1]), value=7)
    elif which == "read":
        _, _, e = node(d, "Read from Text File", [("file (use dialog)", p), ("error in", err)],
                       [("text", "string", "show"), ("refnum out", None, "wire"), ("error out", None, "wire")], lambda *_: ("", None, 7))
    else:
        _, _, e = node(d, "Get File Size", [("file", p), ("error in", err)],
                       [("size (in bytes)", "int64", "show"), ("refnum out", None, "wire"), ("error out", None, "wire")], lambda *_: (0, None, 7))
    code(d, e, value=7)


# --- delimited spreadsheets ---------------------------------------------------------------------
def fmt_cell(kind, v):
    return ("%.3f" % v) if kind == "DBL" else str(v)


def transpose(m): return [list(x) for x in zip(*m)]


@op("Spreadsheet")
def sheet(d, name):
    r = d.p.r; _, p = path(d, "s", "txt")
    kind = r.choice(["DBL", "I64", "string"]); et = {"DBL": "double", "I64": "int64", "string": "string"}[kind]
    vi = "%s Delimited Spreadsheet (%s).vi"
    delim = r.choice([None, ";"]); sep = delim or "\t"
    value = {"DBL": lambda: r.choice([0.0, 1.0, -2.5, 3.125, 1000.0, -0.5, 12.375]),
             "I64": lambda: r.choice([0, 1, -1, 9999999999, -(1 << 40), 42]),
             "string": lambda: r.choice(["a", "Ab", "x y", "42", "Zebra", "q_1", "-3"])}[kind]
    fmt = {"DBL": "%.;%.3f", "I64": "%d", "string": "%s"}[kind]
    F = {}
    reset(d, F, b="", rows=[])
    err = ""
    for i in range(r.randint(1, 2)):
        two = r.random() < .6
        rows, cols = r.randint(1, 4), r.randint(1, 4)
        data = [[value() for _ in range(cols)] for _ in range(rows)] if two else [value() for _ in range(r.randint(1, 5))]
        t = arr2(et) if two else arr(et)
        n = k(d, t, data)
        tp = r.random() < .3
        ins = [("file path (dialog if empty)", p), ("2D data" if two else "1D data", n), ("format (%s)" % {"DBL": "%.3f", "I64": "%d", "string": "%s"}[kind], k(d, "string", fmt))]
        if i: ins.append(("append to file? (new file\\3AF)", k(d, "bool", True)))
        if tp: ins.append(("transpose? (no\\3AF)", k(d, "bool", True)))
        if delim: ins.append(("delimiter (\\5Ct)", k(d, "string", delim)))
        if err: ins.append((ERR, err))

        def w(_p, v, *_, two=two, tp=tp, i=i):
            m = v if two else [v]
            if tp: m = transpose(m)
            if not i: F["b"], F["rows"] = "", []
            F["b"] += "".join(sep.join(fmt_cell(kind, c) for c in row) + "\r\n" for row in m)
            F["rows"] += m
            return None, 0
        _, err = call(d, vi % ("Write", kind), ins, [("new file path (Not A Path if cancelled)", None, ""), ("error out", None, "wire")], w)

    rt = r.random() < .3
    ins = [("file path (dialog if empty)", p), ("format (%s)" % {"DBL": "%.3f", "I64": "%d", "string": "%s"}[kind], k(d, "string", fmt)), (ERR, err)]
    if delim: ins.append(("delimiter (\\5Ct)", k(d, "string", delim)))
    if rt: ins.append(("transpose? (F)", k(d, "bool", True)))

    def rd(*_):
        m = F["rows"]; w_ = max(len(x) for x in m)
        pad = {"DBL": 0.0, "I64": 0, "string": ""}[kind]
        m = [x + [pad] * (w_ - len(x)) for x in m]
        if rt: m = transpose(m)
        first = m[0]
        return m, first, False, len(F["b"]), 0
    _, _, _, _, err = call(d, vi % ("Read", kind), ins,
                           [("all rows", arr2(et), "show"), ("first row", arr(et), "show"), ("EOF?", "bool", ""), ("mark after read (chars.)", "int32", "show"), ("error out", None, "wire")], rd)
    code(d, err)
    node(d, "Read from Text File", [("file (use dialog)", p), ("error in", err)], [("text", "string", "show"), ("error out", None, "")],
         lambda *_: (F["b"].replace("\r\n", "\n"), 0), ' convertEol="true"')


# --- configuration (INI) files ------------------------------------------------------------------
@op("Config File")
def config(d, name):
    r = d.p.r; _, p = path(d, "c", "ini")
    ref, err = openf(d, p)
    err = closef(d, ref, err)

    def opencfg(e):
        _, cref, x = call(d, "Open Config Data.vi", [("configuration file path", p), (ERR, e)],
                          [("file created?", "bool", ""), ("refnum", None, "wire"), ("error out", None, "wire")], lambda *_: (False, None, 0))
        return cref, x

    def closecfg(c, e, write):
        ins = [("refnum", c), (ERR, e)]
        if write is not None: ins.append(("write file if changed (T)", k(d, "bool", write)))
        _, x = call(d, "Close Config Data.vi", ins, [("file path", None, ""), ("error out", None, "wire")], lambda *_: (None, 0))
        return x
    cref, err = opencfg(err)
    S, G = {}, {}            # what the file holds at run time, and what it will hold as known while generating
    d.ops.append(lambda e: S.clear())
    KIND = {"Boolean": "bool", "I32": "int32", "Double": "double", "String": "string"}
    secs = ["General", "sec two", "Z"]
    keys = ["a", "Key 2", "name", "v"]

    def sample(t):
        return {"bool": r.random() < .5, "int32": r.choice([0, 1, -1, 2147483647, -2147483648, 77]), "double": r.choice([0.0, 1.5, -2.25, 1000000.0, 3.141]),
                "string": r.choice(["", "a", "x y", "with \"quotes\"", "back\\slash", "sp  ", "=eq;", "line1\nline2"])}[t]

    def call_key(which, c, e, sec, key, extra, outs, fn):
        ins = [("refnum", c), ("section", k(d, "string", sec)), ("key", k(d, "string", key))] + extra + [(ERR, e)]
        return call(d, "%s Key (%s).vi" % which, ins, outs, fn)
    for _ in range(r.randint(1, 6)):
        sec, key, kd = r.choice(secs), r.choice(keys), r.choice(list(KIND)); t = KIND[kd]; v = sample(t)
        vn = k(d, t, v); G.setdefault(sec, {})[key] = (kd, v)

        def wr(_c, _s, _k, v_, *_, sec=sec, key=key, kd=kd):
            had = key in S.get(sec, {})
            S.setdefault(sec, {})[key] = (kd, v_)
            return had, None, 0
        _, cref, err = call_key(("Write", kd), cref, err, sec, key, [("value", vn)],
                                [("found?", "bool", ""), ("refnum out", None, "wire"), ("error out", None, "wire")], wr)

    def reads(c, e, n):
        for _ in range(n):
            present = [(s, key) for s, m in G.items() for key in m]
            if present and r.random() < .75: sec, key = r.choice(present); kd = G[sec][key][0]
            else: sec, key, kd = r.choice(secs), r.choice(keys + ["nope"]), r.choice(list(KIND))
            t = KIND[kd]
            # a key asked for with a type that did not write it would depend on LabVIEW's parser
            if key in G.get(sec, {}) and G[sec][key][0] != kd: continue
            dflt = sample(t); dn = k(d, t, dflt)

            def rd(_c, _s, _k, d_, *_, sec=sec, key=key):
                hit = S.get(sec, {}).get(key)
                return (hit[1] if hit else d_), hit is not None, None, 0
            _, _, c, e = call_key(("Read", kd), c, e, sec, key, [("default value", dn)],
                                  [("value", t, "show"), ("found?", "bool", "show"), ("refnum out", None, "wire"), ("error out", None, "wire")], rd)
        return c, e
    cref, err = reads(cref, err, r.randint(0, 3))
    if any(G.values()) and r.random() < .4:
        sec = r.choice([s for s in G if G[s]]); key = r.choice(list(G[sec])); del G[sec][key]

        def rm(*_, sec=sec, key=key):
            del S[sec][key]; return True, None, 0
        ins = [("refnum", cref), ("section", k(d, "string", sec)), ("key", k(d, "string", key)), (ERR, err)]
        _, cref, err = call(d, "Remove Key.vi", ins, [("found?", "bool", "show"), ("refnum out", None, "wire"), ("error out", None, "wire")], rm)
    if r.random() < .7:
        sec_names = lambda: [s for s in S]
        _, cref, err = call(d, "Get Section Names.vi", [("refnum", cref), (ERR, err)],
                            [("section names", arr("string"), "show"), ("refnum out", None, "wire"), ("error out", None, "wire")], lambda *_: (sec_names(), None, 0))
    if G and r.random() < .7:
        sec = r.choice(list(G))
        _, _, cref, err = call(d, "Get Key Names.vi", [("refnum", cref), ("section", k(d, "string", sec)), (ERR, err)],
                               [("key names", arr("string"), "show"), ("section exists?", "bool", "show"), ("refnum out", None, "wire"), ("error out", None, "wire")],
                               lambda *_, sec=sec: (list(S[sec]), True, None, 0))
    err = closecfg(cref, err, None)
    cref, err = opencfg(err)
    cref, err = reads(cref, err, r.randint(1, 3))
    err = closecfg(cref, err, r.choice([None, False]))
    code(d, err)


# --- TDMS ---------------------------------------------------------------------------------------
@op("TDMS File")
def tdms(d, name):
    r = d.p.r; _, p = path(d, "m", "tdms")
    et = r.choice(["double", "int32"])
    ref, err = None, ""

    def openm(mode, e):
        ins = [("operation (0\\3Aopen)", k(d, TDMSOPEN, str(mode))), ("file path", p)]
        if e: ins.append((ERR, e))
        ref_, x = node(d, "TDMS Open", ins, [("tdms file out", None, "wire"), ("error out", None, "wire")], lambda *_: (None, 0))
        return ref_, x
    ref, err = openm(2, "")
    G, written = {}, []
    d.ops.append(lambda e: G.clear())
    for _ in range(r.randint(1, 4)):
        g, c = r.choice(["g1", "Group 2"]), r.choice(["a", "b c"])
        data = [r.choice([0, 1, -5, 7, 1000]) for _ in range(r.randint(1, 5))]
        if et == "double": data = [float(x) + .5 for x in data]
        dn = k(d, arr(et), data); written.append((g, c))

        def w(_f, v, *_, g=g, c=c):
            G.setdefault((g, c), []).extend(v); return None, 0
        ref, err = node(d, "TDMS Write", [("tdms file", ref), ("group name in (Untitled)", k(d, "string", g)), ("channel name(s) in (Untitled)", k(d, "string", c)), ("data", dn), (ERR, err)],
                        [("tdms file out", None, "wire"), ("error out", None, "wire")], lambda f_, _g, _c, v, *a, w=w: w(f_, v))
    _, err = node(d, "TDMS Close", [("tdms file", ref), (ERR, err)], [("file path out", None, ""), ("error out", None, "wire")], lambda *_: (None, 0))
    ref, err = openm(r.choice([0, 4]), err)
    for _ in range(r.randint(1, 3)):
        g, c = r.choice(written)
        sample = k(d, arr(et), [])
        off = r.choice([None, 0, 1, 2]); cnt = r.choice([None, 0, 1, 3])
        ins = [("tdms file", ref), ("group name in", k(d, "string", g)), ("channel name(s) in", k(d, "string", c)), ("data type", sample), (ERR, err)]
        if off is not None: ins.append(("offset (0)", k(d, "int64", off)))
        if cnt is not None: ins.append(("count (-1\\3A all)", k(d, "int64", cnt)))

        def rd(*_, g=g, c=c, off=off, cnt=cnt):
            x = G[(g, c)][off or 0:]
            return (x if cnt is None else x[:cnt]), None, 0
        _, ref, err = node(d, "TDMS Read", ins, [("data", arr(et), "show"), ("tdms file out", None, "wire"), ("error out", None, "wire")], rd)
    _, err = node(d, "TDMS Close", [("tdms file", ref), (ERR, err)], [("file path out", None, ""), ("error out", None, "wire")], lambda *_: (None, 0))
    code(d, err)


if DIR: os.makedirs(DIR, exist_ok=True)
