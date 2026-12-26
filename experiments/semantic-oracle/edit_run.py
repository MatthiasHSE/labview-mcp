"""An EDIT of existing code, scored: edit_tasks.py on NI's shipping examples. Is the change there and right, and did
everything not asked for stay?

    <bundle>/python.exe -B edit_run.py setup <dir> --root <LabVIEW>      copies the examples: <dir>/src untouched, <dir>/tree and
                                                                         tree2 the places every version is composed and run in
    ... edit_run.py build <dir> --root <LabVIEW> --name fix [--scripts <aixml-pylabview dir>] [--only e03,e07] [--as edit|wrong|plain]
                                          export, edit, compose in place, put aside in <dir>/fix; `wrong` the falsified edits, `plain` none
    ... edit_run.py place <dir> --name fix       puts them (or --name orig) into the trees; then run.ps1 -Jobs -Dir <dir>/fix
    ... edit_run.py score <dir> --name fix       the verdict of each task; needs a run of --name orig
    ... edit_run.py losses <dir> --root <LabVIEW> --name fix      what else is gone; both read by THIS tree's reader and in the file

The installation is only read. Every version runs at the original's own place, so links, members and callees resolve as in an edit."""
import argparse, collections, hashlib, html, json, os, re, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)      # the bundled Python leaves it out
import corpus
from edit_tasks import T, WRONG, AnyOrder, Doc, Range

OWN = os.path.join(HERE, "..", "..", "scripts", "aixml-pylabview")
J = lambda *p: os.path.join(*p)
un = lambda s: re.sub(r"\\([0-9A-F]{2})", lambda m: chr(int(m[1], 16)), html.unescape(s))
names = lambda tag, xml: list(dict.fromkeys(un(n) for n in re.findall(r'<%s\b[^>]*? _name="([^"]*)"' % tag, text(xml))))


def text(p):
    with open(p, encoding="utf-8") as f: return f.read()


def load(*p): return json.loads(text(J(*p))) if os.path.exists(J(*p)) else {}


def save(v, *p):
    with open(J(*p), "w", encoding="utf-8") as f: json.dump(v, f, indent=1)


class Worker:
    """The resident composer of one tree."""
    def __init__(self, a, scripts): self.a, self.s, self.p = a, os.path.abspath(scripts), None

    def call(self, script, *argv):
        if self.p is None or self.p.poll() is not None:
            env = dict(os.environ, LABVIEW_ROOT=self.a.root, LABVIEWMCP_TARGET_BITNESS="32" if "(x86)" in self.a.root else "64")
            self.p = subprocess.Popen([sys.executable, "-B", J(self.s, "worker.py")], stdin=subprocess.PIPE, env=env,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        self.p.stdin.write(json.dumps({"id": 1, "script": J(self.s, script), "argv": list(argv)}) + "\n"); self.p.stdin.flush()
        line = self.p.stdout.readline(); r = json.loads(line) if line else {"exit": -1, "stderr": "worker ended"}
        if r.get("recycle") or not line: self.close()
        return r["exit"], r.get("stderr", "").strip()[-1500:]

    def read(self, vi, xml):
        if os.path.exists(xml): os.remove(xml)
        return self.call("vi2aixml.py", vi, xml)

    def close(self):
        if self.p is not None: self.p.communicate(); self.p = None


def picked(a): return [t for t in T if not a.only or t["id"] in a.only.split(",")]


def setup(a):
    ex = J(os.path.normpath(a.root), "examples"); w = Worker(a, OWN)      # LabVIEW opens no path with a forward slash
    for t in T:
        top = t["vi"].split("\\")[0]
        for d in ("src", t["tree"]):
            if not os.path.exists(J(a.dir, d, top)): shutil.copytree(J(ex, top), J(a.dir, d, top))
    for r, _, fs in os.walk(a.dir):
        for f in fs: os.chmod(J(r, f), 0o666)      # some ship read-only
    os.makedirs(J(a.dir, "orig"), exist_ok=True)
    for t in T:
        code, err = w.read(J(a.dir, "src", t["run"]), J(a.dir, "orig", t["id"] + ".xml")); assert not code, err
    w.close(); print(len(T), "tasks")


def put(a, t, vi=None):
    """LabVIEW runs the code it compiled for the file before when path and size are the same and the times lie 16 s or less
    apart (measured 2026-12-25): so each file placed is 17 s younger than the one it replaces."""
    to = J(a.dir, t["tree"], t["vi"]); was = os.path.getmtime(to); shutil.copyfile(vi or J(a.dir, "src", t["vi"]), to)
    os.utime(to, (max(time.time(), was + 17),) * 2)


def build(a):
    w = Worker(a, a.scripts); out = J(a.dir, a.name); os.makedirs(out, exist_ok=True); res = load(out, "built.json")
    for t in picked(a):
        n = t["id"]; x0, x1, vi, here = J(out, n + ".orig.xml"), J(out, n + ".xml"), J(out, n + ".vi"), J(a.dir, t["tree"], t["vi"])
        if vars(a)["as"] == "wrong" and n not in WRONG: continue
        edit = {"edit": t["edit"], "plain": lambda d: None}.get(vars(a)["as"]) or WRONG[n][0]
        for f in (x1, vi):
            if os.path.exists(f): os.remove(f)
        put(a, t); code, err = w.read(here, x0); r = {"stage": "read", "why": err}
        if not code:
            d = Doc(text(x0)); r = {"stage": "ok", "why": ""}
            try: edit(d)
            except AssertionError as e: r = {"stage": "edit", "why": str(e)}      # the export lacks what the edit names
            if r["stage"] == "ok":
                with open(x1, "w", encoding="utf-8", newline="\n") as f: f.write(d.s)
                if a.how == "patch":      # the change written into the original, nothing regenerated
                    code, err = w.call("patch_edit.py", here, x0, x1, here, "--labview-root", a.root)
                else: code, err = w.call("aixml2vi.py", "--labview-root", a.root, x1, here)
                if code: r = {"stage": "compose", "why": err}
                else: shutil.copyfile(here, vi)
        put(a, t); res[n] = r; print(n, r["stage"], r["why"][-400:], flush=True)
    w.close(); save(res, out, "built.json")


def place(a):
    jobs = {}; out = J(a.dir, a.name)
    for t in T: put(a, t)
    for t in picked(a):
        n = t["id"]; xs = [J(a.dir, "orig", n + ".xml")]
        if a.name != "orig":
            if load(out, "built.json").get(n, {}).get("stage") != "ok": continue
            put(a, t, J(out, n + ".vi")); xs += [J(out, n + ".xml")] if t["run"] == t["vi"] else []
        read = list(dict.fromkeys(i for x in xs for i in names("Indicator", x))); has = names("Control", xs[-1])
        for k, s in enumerate(t["sets"], 1):      # the original lacks the controls an edit adds
            jobs["%s_%d" % (n, k)] = {"path": os.path.abspath(J(a.dir, t["tree"], t["run"])), "set": {c: v for c, v in s.items() if c in has}, "read": read}
    save(jobs, out, "jobs.json"); print(len(jobs), "runs")


def near(a, b):
    if isinstance(b, str) and b.startswith("=~"): return isinstance(a, str) and re.search(b[2:], a) is not None
    if isinstance(b, Range): return isinstance(a, (int, float)) and b[0] <= a <= b[1]
    if isinstance(b, AnyOrder): return isinstance(a, list) and sorted(a) == sorted(b)
    if isinstance(b, (list, tuple)): return isinstance(a, list) and len(a) == len(b) and all(map(near, a, b))
    if isinstance(b, (str, bool)) or b is None: return type(a) == type(b) and a == b
    if isinstance(b, dict): return "error" in b and isinstance(a, dict) and "error" in a      # a type ActiveX does not hand out
    return isinstance(a, (int, float)) and not isinstance(a, bool) and abs(a - b) <= 1e-9 * max(1, abs(b))


def score(a):
    o, r, b = load(a.dir, "orig", "actual.json"), load(a.dir, a.name, "actual.json"), load(a.dir, a.name, "built.json"); res = {}
    for t in picked(a):
        n, why, asked, kept = t["id"], [], [], []
        if n not in b: continue
        if b[n]["stage"] != "ok": k = "refused"; why = [b[n]["stage"] + ": " + b[n]["why"][-400:]]
        else:
            st = [r.get("%s_%d" % (n, i), {"state": "not run"}) for i in range(1, len(t["sets"]) + 1)]
            for i, (s, x) in enumerate(zip(t["sets"], st), 1):
                if x["state"] != "ran": why.append("set %d: %s %s" % (i, x["state"], x.get("message", ""))); continue
                was = o["%s_%d" % (n, i)]["outputs"]; want = t["expect"](s, was); got = x["outputs"]
                asked += ["set %d %s: wanted %.120s, got %.120s" % (i, q, v, got.get(q)) for q, v in want.items() if not near(got.get(q), v)]
                kept += ["set %d %s: was %.120s, is %.120s" % (i, q, v, got.get(q)) for q, v in was.items()
                         if q not in want and q not in t["skip"] and not near(got.get(q), v)]
            k = "broken" if any(x["state"] == "broken" for x in st) else "not run" if why else "requested wrong" if asked else "untouched wrong" if kept else "right"
            why += asked + kept
        res[n] = k; print(n, k, "| " + " | ".join(why)[:700] if why else "")
    save(res, a.dir, a.name, "score.json"); print(dict(collections.Counter(res.values())))


def in_file(vi):
    """What the file holds, past every reader: the visible texts and object classes of panel and diagram, the icon."""
    import lvheap      # of --scripts' own tree: main() puts it on the path
    d = tempfile.mkdtemp(prefix="oracle_edit_"); out = {}
    try:
        lvheap.extract(vi, d)
        for f in os.listdir(d):
            q = re.search(r"_(FPHb|BDHb)\w*\.xml$", f)
            if q:
                s = re.sub(r'class="label"[^>]*>\s*<objFlags>(\d+)</objFlags>(?:(?!</label>|</SL__arrayElement>).)*?</text>',
                           lambda m: "" if int(m[1]) & 8 else m[0], text(J(d, f)), flags=re.S)      # a hidden label is no loss
                shown = [un(z.strip()) for z in re.findall(r"<text>(.*?)</text>", s, re.S) if "CDATA" not in z]
                out["texts " + q[1]] = collections.Counter(z[:90] for z in shown if len(z) > 3)
                out["objects " + q[1]] = collections.Counter(re.findall(r'class="(tabControl|page|stdGraph|stdClust|stdNum|stdString|stdBool|stdRing|indArr)"', s))
            if re.search(r"_icl8\w*\.png$", f):
                with open(J(d, f), "rb") as h: out["icon"] = collections.Counter([hashlib.md5(h.read()).hexdigest()])
    finally: shutil.rmtree(d, ignore_errors=True)
    return out


def losses(a):
    w = Worker(a, OWN); b = load(a.dir, a.name, "built.json"); res = {}; tmp = J(a.dir, a.name)
    trailer = lambda s: collections.Counter(re.sub(r'\s*\b(?:uids?|net)="[^"]*"', "", x) for x in re.findall(r"<\?lvmcp (?!linkcheck|express|calllink|paneflags).*?\?>", s[s.rindex("</VI>"):]))
    notes = lambda s: collections.Counter(re.sub(r"\d+", "#", x)[:200] for x in re.findall(r"<!-- vi2aixml: (.*?) -->", s, re.S))
    for t in picked(a):
        n = t["id"]; here = J(a.dir, t["tree"], t["vi"]); x = [J(tmp, n + e) for e in (".was.xml", ".want.xml", ".is.xml")]
        if b.get(n, {}).get("stage") != "ok": continue
        put(a, t); code, err = w.read(here, x[0]); assert not code, err
        d = Doc(text(x[0])); t["edit"](d)      # the edit's own changes are no loss
        with open(x[1], "w", encoding="utf-8", newline="\n") as f: f.write(d.s)
        put(a, t, J(tmp, n + ".vi")); code, err = w.read(here, x[2]); assert not code, err
        put(a, t); r = {k: v for k, v in corpus.changes(x[1], x[2]).items() if v}
        for k, v in (("trailer", trailer), ("announced", notes)): r[k] = sorted((v(text(x[1])) - v(text(x[2]))).elements())
        p, q = in_file(J(a.dir, "src", t["vi"])), in_file(J(tmp, n + ".vi"))
        for k in p: r["file: " + k] = sorted((p[k] - q.get(k, collections.Counter())).elements())
        res[n] = r = {k: v for k, v in r.items() if v}; print("==", n, t["vi"])
        for k, v in r.items(): print("   %s (%d): %s" % (k, len(v), " ## ".join(str(z)[:110] for z in v[:8])), flush=True)
    w.close(); save(res, tmp, "losses.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("what", choices=["setup", "build", "place", "score", "losses"]); ap.add_argument("dir")
    ap.add_argument("--root"); ap.add_argument("--name", default="orig"); ap.add_argument("--only"); ap.add_argument("--scripts", default=OWN)
    ap.add_argument("--how", choices=["compose", "patch"], default="compose")
    ap.add_argument("--as", choices=["edit", "wrong", "plain"], default="edit")
    a = ap.parse_args(); a.dir = os.path.abspath(a.dir); sys.path[1:1] = [os.path.abspath(OWN), os.path.abspath(J(OWN, ".."))]
    if a.what in ("setup", "build", "losses") and not a.root: ap.error("--root <LabVIEW>")
    globals()[a.what](a)
