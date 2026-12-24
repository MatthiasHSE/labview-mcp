"""Compose every program of a folder through resident composer workers, no LabVIEW.

    <bundle>/python.exe compose.py <dir> [--jobs 6] [--scripts <aixml-pylabview dir>]
    ... compose.py <new dir> --reread <dir>     read each VI of <dir> back to AIXML first: the edit route
"""
import argparse, collections, glob, json, os, re, shutil, subprocess, sys, threading

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir"); ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--scripts", default=os.path.join(HERE, "..", "..", "scripts", "aixml-pylabview"))
    ap.add_argument("--reread")
    a = ap.parse_args(); s = os.path.abspath(a.scripts); local = threading.local(); procs = []

    def one(xml):
        if a.reread:
            src, xml = xml, os.path.join(os.path.abspath(a.dir), os.path.basename(xml)[:-3] + ".xml")
            n, code, err = send("vi2aixml.py", src, xml)
            if code: return n, code, "READ: " + err
        return send("aixml2vi.py", xml, xml[:-4] + ".vi")

    def send(script, src, dst):
        p = getattr(local, "p", None)
        if p is None or p.poll() is not None:
            p = local.p = subprocess.Popen([sys.executable, "-B", os.path.join(s, "worker.py")], stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
            procs.append(p)
        if os.path.exists(dst): os.remove(dst)
        p.stdin.write(json.dumps({"id": 1, "script": os.path.join(s, script), "argv": [src, dst]}) + "\n"); p.stdin.flush()
        line = p.stdout.readline()
        r = json.loads(line) if line else {"exit": -1, "stderr": "worker ended"}
        return os.path.basename(src).rsplit(".", 1)[0], r["exit"], r.get("stderr", "").strip()[-600:]
    if a.reread:
        os.makedirs(a.dir, exist_ok=True); shutil.copy(os.path.join(a.reread, "expected.json"), a.dir)
    todo, res = sorted(glob.glob(os.path.join(os.path.abspath(a.reread or a.dir), "s*.vi" if a.reread else "s*.xml"))), []

    def drain():   # the bundled Python has no concurrent.futures
        while True:
            try: x = todo.pop()
            except IndexError: return
            res.append(one(x))
    ts = [threading.Thread(target=drain) for _ in range(a.jobs)]
    for t in ts: t.start()
    for t in ts: t.join()
    res.sort()
    for p in procs: p.stdin.close()
    bad = {n: e for n, c, e in res if c}
    with open(os.path.join(a.dir, "composed.json"), "w") as f: json.dump({"refused": bad, "ok": [n for n, c, _ in res if not c]}, f, indent=1)
    print("%d composed, %d refused" % (len(res) - len(bad), len(bad)))
    top = collections.defaultdict(list)
    for n, e in bad.items(): top[re.sub(r"\d+", "#", e.splitlines()[-1] if e else "?")[:170]].append(n)
    for k, v in sorted(top.items(), key=lambda x: -len(x[1]))[:25]: print("%4d  %s   e.g. %s" % (len(v), k, v[0]))


if __name__ == "__main__":
    main()
