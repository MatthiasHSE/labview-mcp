"""patch_edit.py on real code: the same small edit in many VIs - a new constant, a node and an indicator on the top level, and
one existing scalar constant changed - then read back. Everything else has to export as before.

    <bundle>/python.exe -B patch_corpus.py <corpus dir of corpus.py pick> --root <LabVIEW> --name p1 [--of fin --why refused|all]
                                           [--part 0/3] [--count 100] [--seconds 100]
Resumes: what <dir>/<name>/patch-*.json holds already is not done again."""
import argparse, collections, json, os, random, re, shutil, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import corpus
from edit_run import OWN, Worker, text
from edit_tasks import Doc

J = os.path.join


def edit(d):
    """-> the constant changed, or None"""
    d.ind("lvmcp Added", "double", d.node("Increment", {"x": d.const("double", "7.5")}, ["x+1"]))
    for m in re.finditer(r'<Constant\b[^>]*>', d.s):
        t = m[0]
        q = re.search(r'\stype="(int32|double|string|bool)(?:\.[^"]*)?"', t); u = re.search(r'\suid="(\d+)"', t)[1]; v = re.search(r'\svalue="([^"]*)"', t)
        if q and v and "style=" not in t and "ctl=" not in t and int(u) < 200000:
            new = {"int32": "7", "double": "7", "string": "lvmcp", "bool": "false" if v[1] == "true" else "true"}[q[1]]
            if new != v[1]: d.attr(u, "value", new); return u


def main(a):
    d = os.path.abspath(a.dir); vis = corpus.load(d, "vis.json"); res0 = corpus.load(d, "result-%s.json" % a.of, {}); work = J(d, a.name); os.makedirs(work, exist_ok=True)
    k, n = map(int, a.part.split("/")); mine = J(a.name, "patch-%d.json" % k); res = corpus.load(d, mine, {})
    todo = sorted(x for x in (vis if a.why == "all" else res0) if a.why == "all" or res0[x].get("stage") == "compose")
    if a.count: random.Random(a.seed).shuffle(todo); todo = todo[:a.count]
    w = Worker(a, a.scripts); end = time.time() + a.seconds
    for x in todo[k::n]:
        if x in res: continue
        if time.time() > end: print("more to do"); break
        rel = vis[x]; here = J(d, a.tree, rel); out = J(work, x + ".vi"); x0, x1, x2 = (J(work, x + e) for e in (".was.xml", ".want.xml", ".is.xml"))
        r = {"vi": rel, "stage": "read"}; code, r["why"] = w.read(here, x0)
        if not code:
            doc = Doc(text(x0)); r["constant"] = edit(doc); r["stage"] = "patch"
            with open(x1, "w", encoding="utf-8", newline="\n") as f: f.write(doc.s)
            code, r["why"] = w.call("patch_edit.py", here, x0, x1, out, "--labview-root", a.root)
            if not code:
                keep = J(work, x + ".orig"); shutil.copyfile(here, keep); r["stage"] = "readback"      # read at its own place: links are relative
                try: shutil.copyfile(out, here); code, r["why"] = w.read(here, x2)
                finally: shutil.copyfile(keep, here); os.remove(keep)
                if not code:
                    ch = {p: q for p, q in corpus.changes(x1, x2).items() if q}; r["stage"] = "changed" if ch else "ok"; r["changes"] = ch
        res[x] = r
    w.close(); corpus.save(d, mine, res); print(k, dict(collections.Counter(r["stage"] for r in res.values())), "of", len(todo[k::n]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("dir"); ap.add_argument("--root", required=True); ap.add_argument("--name", default="p1")
    ap.add_argument("--of", default="base"); ap.add_argument("--why", default="refused"); ap.add_argument("--part", default="0/1"); ap.add_argument("--count", type=int, default=0)
    ap.add_argument("--seed", type=int, default=1); ap.add_argument("--seconds", type=float, default=100); ap.add_argument("--scripts", default=OWN); ap.add_argument("--tree", default="B")
    main(ap.parse_args())
