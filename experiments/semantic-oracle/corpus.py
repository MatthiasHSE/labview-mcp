"""The EDIT route on real code: read NI's shipping examples, compose each again IN ITS PLACE, read the copy back.

    <bundle>/python.exe -B corpus.py pick <dir> --root <LabVIEW>      copies the examples twice: <dir>/A and <dir>/B
    ... corpus.py pass <dir> --root <LabVIEW> --name base [--count 200 --seed 1] [--jobs 2] [--scripts <aixml-pylabview dir>]
    ... corpus.py pass <dir> --root <LabVIEW> --name fix --of base --why 'digitalwaveform'   only what base refused so
    ... corpus.py rank <dir> --name base     refusals ranked by the VIs each one blocks; what the round trip changed
    ... corpus.py load <dir> --name base     puts the copies into B; then run.ps1 -LoadOnly on <dir>/A and on <dir>/B
    ... corpus.py broken <dir> --name base   copies that are broken where the original is executable

The installation is only ever READ. A copy is composed at the original's own place in the tree B, so relative links,
library and class members and their private callees resolve as in an edit; it is then put aside and the original goes
back, so every VI is composed among untouched callees.
"""
import argparse, collections, glob, json, os, random, re, shutil, subprocess, sys, threading
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
# needs a device, a target or a toolkit this pass is not about; the last one aborts LabVIEW on load
SKIP = re.compile(r"\\(CompactRIO|R Series|FPGA|RIO|Real-Time[^\\]*|Scan Engine|DAQmx|Instrument IO|IMAQ[^\\]*|Vision[^\\]*|"
                  r"FlexRIO[^\\]*|Industrial Communications[^\\]*|niRF[^\\]*|NI-[^\\]*|Motion[^\\]*)\\|Update Open Thermocouple", re.I)


def load(d, name, default=None):
    p = os.path.join(d, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


def save(d, name, v):
    with open(os.path.join(d, name), "w", encoding="utf-8") as f: json.dump(v, f, indent=1)


def pick(a):
    ex = os.path.join(os.path.normpath(a.root), "examples")   # LabVIEW opens no path with a forward slash
    for t in "AB": shutil.copytree(ex, os.path.join(a.dir, t), dirs_exist_ok=True)
    for t in "AB":
        for f in glob.glob(os.path.join(a.dir, t, "**", "*"), recursive=True): os.chmod(f, 0o666)   # some ship read-only
    vis = sorted(p[len(ex) + 1:] for p in glob.glob(os.path.join(ex, "**", "*.vi"), recursive=True) if not SKIP.search(p[len(ex):]))
    save(a.dir, "vis.json", {"nc_%05d" % i: p for i, p in enumerate(vis)}); print("%d VIs" % len(vis))


def sample(a, vis):
    if a.only: return a.only.split(",")
    if a.of:
        return [n for n, r in load(a.dir, "result-%s.json" % a.of).items() if re.search(a.why or "", json.dumps(r, ensure_ascii=False))]
    if not a.count: return list(vis)
    by = collections.defaultdict(list); rnd = random.Random(a.seed); out = []
    for n, p in vis.items(): by[os.path.dirname(p)].append(n)
    for v in by.values(): rnd.shuffle(v)
    folders = sorted(by); rnd.shuffle(folders)
    while len(out) < min(a.count, len(vis)):          # one VI per folder, then a second round
        for f in folders:
            if by[f] and len(out) < a.count: out.append(by[f].pop())
    return out


def run_pass(a):
    s = os.path.abspath(a.scripts); d = os.path.abspath(a.dir); vis = load(d, "vis.json"); local = threading.local()
    todo = sorted(sample(a, vis), reverse=True); procs = []; res = {}; work = os.path.join(d, a.name); os.makedirs(work, exist_ok=True)
    total = len(todo)
    env = dict(os.environ, LABVIEW_ROOT=a.root, LABVIEWMCP_TARGET_BITNESS="32" if "(x86)" in a.root else "64")

    def send(script, *argv):
        p = getattr(local, "p", None)
        if p is None or p.poll() is not None:
            p = local.p = subprocess.Popen([sys.executable, "-B", os.path.join(s, "worker.py")], stdin=subprocess.PIPE, env=env,
                                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
            procs.append(p)
        p.stdin.write(json.dumps({"id": 1, "script": os.path.join(s, script), "argv": list(argv)}) + "\n"); p.stdin.flush()
        line = p.stdout.readline(); r = json.loads(line) if line else {"exit": -1, "stderr": "worker ended"}
        if r.get("stale"): raise SystemExit("the scripts changed during the pass: give it a copy with --scripts")
        if r.get("recycle") and p.poll() is None: p.stdin.close(); local.p = None
        return r["exit"], r.get("stderr", "").strip()[-900:]

    def one(n):
        here = os.path.join(d, "B", vis[n]); x1, vi, x2 = (os.path.join(work, n + e) for e in (".xml", ".vi", ".back.xml"))
        for f in (x1, vi, x2):
            if os.path.exists(f): os.remove(f)
        shutil.copy2(os.path.join(d, "A", vis[n]), here)      # `load` leaves the copies it loaded in B
        code, err = send("vi2aixml.py", here, x1)
        if code: return {"stage": "read", "why": err}
        try:
            code, err = send("aixml2vi.py", "--labview-root", a.root, x1, here)
            if code: return {"stage": "compose", "why": err}
            code, err = send("vi2aixml.py", here, x2)
            shutil.copy(here, vi); again = ""
            if a.twice and not code:      # an edited VI is edited again
                c2, again = send("aixml2vi.py", "--labview-root", a.root, x2, here); again = again if c2 else ""
        finally:
            shutil.copy2(os.path.join(d, "A", vis[n]), here + ".part~"); os.replace(here + ".part~", here)
        if code: return {"stage": "reread", "why": err}
        return {"stage": "again" if again else "ok", "why": again, "changed": changes(x1, x2)}

    def drain():
        while True:
            try: n = todo.pop()
            except IndexError: return
            try: res[n] = one(n)
            except SystemExit as ex: print(ex, flush=True); todo.clear(); return
            except Exception as ex: res[n] = {"stage": "harness", "why": repr(ex)}
            if len(res) % 100 == 0: print(len(res), "of", total, flush=True)
    ts = [threading.Thread(target=drain) for _ in range(a.jobs)]
    for t in ts: t.start()
    for t in ts: t.join()
    for p in procs:
        try: p.stdin.close()
        except OSError: pass      # it ended by itself
    save(d, "result-%s.json" % a.name, dict(sorted(res.items()))); rank(a)


def pairs(s):
    """name:net pairs of an inputs= or outputs=; an escaped comma or colon is \\2C, \\3A"""
    return [tuple(p.split(":", 1)) if ":" in p else (p, "") for p in (s or "").split(",") if p]


def shape(path):
    """The document as a multiset of facts in which every uid, net name and tunnel number is replaced by what it
    MEANS (a net is where it comes from, through the tunnels), so a renumbered copy is equal."""
    raw = open(path, encoding="utf-8").read(); root = ET.fromstring(raw[:raw.index("</VI>") + 5] if "</VI>" in raw else raw)
    els = [e for e in root.iter() if isinstance(e.tag, str) and e is not root]
    up = {c: p for p in root.iter() for c in p}

    def label(e):
        if e.tag == "Tunnel": return "Tunnel " + (e.get("_id") or "").rstrip("0123456789")
        if e.tag == "CaseFrame": return "CaseFrame " + re.sub(r"Error \.\.", "Error", e.get("selector") or "")   # one frame, two spellings
        return "%s %s" % (e.tag, e.get("_name") or e.get("instance") or e.get("target") or "")
    made, readers = {}, collections.Counter()
    for e in els:
        for t, net in pairs(e.get("outputs")) + [(k, e.get(k)) for k in ("selectout", "count", "maxout") if e.get(k)]:
            if net: made.setdefault(net, (e, t))
        for t, net in pairs(e.get("inputs")) + [("", e.get(k)) for k in ("selectin", "maxin", "workersin", "timeoutin") if e.get(k)]: readers[net] += 1

    def comes(net, depth=0):
        if not net: return ""
        if net not in made: return "?"
        e, t = made[net]
        if e.tag != "Tunnel" or depth > 3: return "%s.%s" % (label(e), t)
        halves = [e] if e.get("inputs") else [
            x for x in ([c for f in up[e] for c in f] if e.get("_id", "").startswith("Out") else list(up[up[e]]) if up[e] in up else [])
            if x.tag == "Tunnel" and x.get("_id") == e.get("_id") and x.get("inputs")]
        return "Tunnel(%s)" % " ".join(sorted({comes(n, depth + 1) for h in halves for _, n in pairs(h.get("inputs"))}))
    out = collections.Counter()
    for e in els:
        base = (label(e), label(up[e]) if up[e] is not root else "root")
        out[base + ("element", "")] += 1
        if e.get("instance"): out[base + ("polymorphic", "")] += 1
        for k, v in e.attrib.items():
            if k in ("uid", "uid_parent", "inputs", "outputs", "_name", "_id", "selector", "instance", "target", "adapt"): continue
            if k == "mode" and label(e) == "Tunnel In": continue    # NI marks tunnels `index` that a scalar feeds
            if k in ("selectout", "count", "maxout") or v in made: v = comes(v)
            out[base + ("@" + k, v)] += 1
        for t, net in pairs(e.get("inputs")): out[base + ("in " + t, comes(net))] += 1
        for t, net in pairs(e.get("outputs")): out[base + ("out " + t, min(readers[net], 1) if net else 0)] += 1
    for k, v in root.attrib.items():
        if k != "_name": out[("VI", "", "@" + k, v)] += 1
    return out


def changes(x1, x2):
    p, q = shape(x1), shape(x2)
    return {"lost": [list(k) for k in (p - q)], "new": [list(k) for k in (q - p)]}


def rank(a):
    d = a.dir; res = load(d, "result-%s.json" % a.name); w = os.path.join(d, a.name)
    if a.what == "rank":      # the comparison is this script's: compare again, compose nothing
        for k, r in res.items():
            if r["stage"] == "ok": r["changed"] = changes(os.path.join(w, k + ".xml"), os.path.join(w, k + ".back.xml"))
        save(d, "result-%s.json" % a.name, res)
    n = collections.Counter(r["stage"] for r in res.values())
    print("  ".join("%s %d" % x for x in n.most_common()))
    same = [k for k, r in res.items() if r["stage"] == "ok" and not r["changed"]["lost"] and not r["changed"]["new"]]
    print("round trip unchanged: %d of %d" % (len(same), n["ok"]))
    top = collections.defaultdict(list)
    for k, r in res.items():
        if r["stage"] != "ok":
            w = r["why"].splitlines()[-1] if r["why"] else "?"
            top[r["stage"] + ": " + re.sub(r"\d+", "#", w)[:210]].append(k)
    for k, v in sorted(top.items(), key=lambda x: -len(x[1]))[:a.top]: print("%4d  %s   e.g. %s" % (len(v), k, v[0]))
    diff = collections.defaultdict(set)
    for k, r in res.items():
        for side in ("lost", "new"):
            for f in r.get("changed", {}).get(side, []): diff[side, re.sub(r" .*", "", f[0]), f[2]].add(k)
    print("changed by the round trip:")
    for k, v in sorted(diff.items(), key=lambda x: -len(x[1]))[:a.top]: print("%4d  %s   e.g. %s" % (len(v), " ".join(k), sorted(v)[0]))


def to_load(a):
    d = os.path.abspath(a.dir); vis = load(d, "vis.json"); res = load(d, "result-%s.json" % a.name)
    ok = [n for n, r in res.items() if r["stage"] == "ok" and (not a.only or n in a.only.split(","))]
    for n, p in vis.items():      # B holds exactly this pass's copies, whatever an earlier one left
        src = os.path.join(d, a.name, n + ".vi") if n in ok else os.path.join(d, "A", p)
        shutil.copy2(src, os.path.join(d, "B", p))
    for t in "AB": save(os.path.join(d, t), "composed.json", {"ok": [os.path.join(d, t, vis[n])[:-3] for n in ok]})
    save(d, "loaded.json", ok); print("%d to load" % len(ok))


def broken(a):
    d = os.path.abspath(a.dir); vis = load(d, "vis.json"); o, c = load(d + "/A", "actual.json"), load(d + "/B", "actual.json")
    t = collections.Counter(); bad = []
    for n in load(d, "loaded.json"):
        x, y = (r.get(os.path.join(d, k, vis[n])[:-3], {}).get("state") for r, k in ((o, "A"), (c, "B"))); t[x, y] += 1
        if x == "executable" and y != x: bad.append(n)
    for k, v in t.most_common(): print("%4d  original %s, copy %s" % (v, *k))
    for n in bad: print(n, vis[n])
    save(d, "broken-%s.json" % a.name, bad)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("what", choices=["pick", "pass", "rank", "load", "broken"]); ap.add_argument("dir")
    ap.add_argument("--root"); ap.add_argument("--name", default="base"); ap.add_argument("--count", type=int); ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--of"); ap.add_argument("--why"); ap.add_argument("--only"); ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--twice", action="store_true", help="compose the copy's own AIXML too: the second edit")
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--scripts", default=os.path.join(HERE, "..", "..", "scripts", "aixml-pylabview"))
    a = ap.parse_args(); {"pick": pick, "pass": run_pass, "rank": rank, "load": to_load, "broken": broken}[a.what](a)
