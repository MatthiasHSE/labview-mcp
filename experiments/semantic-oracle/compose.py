"""Compose every program of a folder through resident composer workers, no LabVIEW.

    <bundle>/python.exe compose.py <dir> [--jobs 1] [--scripts <aixml-pylabview dir>]
    ... compose.py <new dir> --reread <dir>     read each VI of <dir> back to AIXML first: the edit route
"""
import argparse, collections, glob, json, os, re, shutil, subprocess, sys, threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))      # the bundled Python leaves it out
import make_class

HERE = os.path.dirname(os.path.abspath(__file__))


def make_ctl(scripts, vi):
    """The one-control VI -> a typedef .ctl beside it, by the steps of lvai_create_typedef's file route."""
    sys.path[:0] = [p for p in (scripts, os.path.dirname(scripts)) if p not in sys.path]
    import lvheap, tempfile
    name = os.path.basename(vi)[:-3]; tmp = tempfile.mkdtemp(prefix="oracle_ctl_")
    try:
        main_xml = lvheap.extract(vi, tmp)
        p = subprocess.run([sys.executable, "-B", os.path.join(scripts, "..", "pylv-compose-ctl.py"), main_xml, name + ".ctl"], capture_output=True, text=True)
        if p.returncode: return p.returncode, "TYPEDEF: " + p.stderr
        lvheap.rebuild(main_xml, vi[:-3] + ".ctl"); os.remove(vi)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    return 0, ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir"); ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--scripts", default=os.path.join(HERE, "..", "..", "scripts", "aixml-pylabview"))
    ap.add_argument("--reread")
    a = ap.parse_args(); s = os.path.abspath(a.scripts); workers = [None] * a.jobs

    def one(xml, k):
        if a.reread:
            src, xml = xml, os.path.join(os.path.abspath(a.dir), flat(xml)[:-3] + ".xml")
            n, code, err = send("vi2aixml.py", src, xml, k)
            if code: return n, code, "READ: " + err
        n = os.path.basename(xml)[:-4]; m = re.match(r"m\d+_([^~]+)~(.+)$", n)     # a class member goes into its class's folder
        vi = os.path.join(os.path.dirname(xml), *m.groups()) + ".vi" if m else xml[:-4] + ".vi"
        n, code, err = send("aixml2vi.py", xml, vi, k, *(["--default-pane", "4815"] if m else []))
        if n[0] == "t" and not code: code, err = make_ctl(s, xml[:-4] + ".vi")
        return n, code, err

    def flat(vi):
        """The file name of a VI in this folder; a member's is the one its AIXML had, m<height>_<Class>~<Method>."""
        c, f = os.path.split(vi); c = os.path.basename(c)
        return next((os.path.basename(x)[:-4] + ".vi" for x in glob.glob(os.path.join(src, "m*_%s~%s.xml" % (glob.escape(c), glob.escape(f[:-3]))))), f)

    def vis(stage):
        """What a stage reads: the generated AIXML, or the VI made from it."""
        xs = sorted(glob.glob(os.path.join(src, stage + ".xml")))
        if not a.reread: return xs
        at = [re.sub(r"m\d+_([^~]+)~", lambda m: m.group(1) + os.sep, x)[:-4] + ".vi" for x in xs]
        return [v for v in at if os.path.exists(v)]

    def send(script, src, dst, k, *more):      # worker k is thread k's own, in every stage
        p = workers[k]
        if p is None or p.poll() is not None:
            p = workers[k] = subprocess.Popen([sys.executable, "-B", os.path.join(s, "worker.py")], stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        if os.path.exists(dst): os.remove(dst)
        p.stdin.write(json.dumps({"id": 1, "script": os.path.join(s, script), "argv": [src, dst, *more]}) + "\n"); p.stdin.flush()
        line = p.stdout.readline()
        r = json.loads(line) if line else {"exit": -1, "stderr": "worker ended"}
        if r.get("recycle") or not line:        # this worker ends itself after that answer
            p.stdin.close(); p.wait(); workers[k] = None
        for x in r.get("stdout", "").splitlines():
            if x.startswith("typedef"): bound[x.split(" ")[0] + (" " + x.split("|")[-1] if "Not" in x.split(" ")[0] else "")] += 1
        return os.path.basename(src if script[0] == "a" else dst)[:-4], r["exit"], r.get("stderr", "").strip()[-600:]
    if a.reread:
        os.makedirs(a.dir, exist_ok=True); shutil.copy(os.path.join(a.reread, "expected.json"), a.dir)
    src, res, todo, bound = os.path.abspath(a.reread or a.dir), [], [], collections.Counter()
    # the server's StaleLoads for a route past the server: LabVIEW runs the code of the file before when path and size are
    # the same and the times lie 16 s or less apart (docs/labview-state.md 6)
    was = {f: os.path.getmtime(f) for f in glob.glob(os.path.join(a.dir, "*.vi"))}

    def drain(k):   # the bundled Python has no concurrent.futures
        while True:
            try: x = todo.pop()
            except IndexError: return
            res.append(one(x, k))
    try:
        for f in sorted(glob.glob(os.path.join(src, "k_*.json"))):        # the .lvclass files, parents first, before any member
            if a.reread: shutil.copy(f, a.dir)
            with open(f) as h: ks = json.load(h)["classes"]
            for c in ks:
                code, err = make_class.make(os.path.abspath(a.dir), c["name"], c["parent"], c["fields"], c["members"],
                                            lambda x, v: send("aixml2vi.py", x, v, 0)[1:], s,
                                            c.get("faces", ()), c.get("props", ()), c.get("iface", False))
                res.append((c["name"], code, err))
        # typedefs, then callees from the leaves up (c0, c1, ...), then the programs
        for stage in (["t_*"] if not a.reread else []) + ["%s%d_*" % (c, k) for k in range(12) for c in "mc"] + ["s*"]:
            todo += vis(stage)
            ts = [threading.Thread(target=drain, args=(k,)) for k in range(min(a.jobs, len(todo)))]
            for t in ts: t.start()
            for t in ts: t.join()
    finally:
        for p in workers:
            if p is not None: p.stdin.close(); p.wait()
    done = {os.path.join(a.dir, n + ".vi") for n, c, _ in res if not c}
    for f, t in was.items():
        if os.path.exists(f) and f in done and abs(os.path.getmtime(f) - t) < 21: os.utime(f, (t + 21, t + 21))
    res.sort()
    bad = {n: e for n, c, e in res if c}
    with open(os.path.join(a.dir, "composed.json"), "w") as f: json.dump({"refused": bad, "ok": [n for n, c, _ in res if not c and n[0] == "s"]}, f, indent=1)
    print("%d composed, %d refused" % (len(res) - len(bad), len(bad)))
    for k, v in bound.most_common(): print("%4d  %s" % (v, k))
    top = collections.defaultdict(list)
    for n, e in bad.items(): top[re.sub(r"\d+", "#", e.splitlines()[-1] if e else "?")[:170]].append(n)
    for k, v in sorted(top.items(), key=lambda x: -len(x[1]))[:25]: print("%4d  %s   e.g. %s" % (len(v), k, v[0]))


if __name__ == "__main__":
    main()
