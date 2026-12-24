"""expected.json against actual.json. A program's FIRST wrong value names the suspect; what follows
from it is counted apart.      compare.py <dir> [--show 12]"""
import argparse, collections, json, math, os


def same(a, b, t):
    if isinstance(a, list) or isinstance(b, list):
        return isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and all(same(x, y, t) for x, y in zip(a, b))
    if isinstance(a, bool) or isinstance(b, bool) or isinstance(a, str) or isinstance(b, str): return a == b and type(a) is type(b)
    if b is None or isinstance(b, dict): return False
    return a == b or ("double" in t or "single" in t) and math.isclose(a, b, rel_tol=2e-7 if "single" in t else 1e-12, abs_tol=1e-300)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("dir"); ap.add_argument("--show", type=int, default=12); a = ap.parse_args()
    exp, act = (json.load(open(os.path.join(a.dir, f))) for f in ("expected.json", "actual.json"))
    st, sus, checked, wrong = collections.Counter(), collections.defaultdict(list), 0, 0
    broken = []
    for n, r in act.items():
        st[r["state"]] += 1
        if r["state"] == "broken": broken.append(n)
        first = True
        for o, x in exp.get(n, {}).get("outputs", {}).items():
            if "outputs" not in r: break
            checked += 1
            if not same(x["value"], r["outputs"].get(o), x["type"]):
                wrong += 1
                if first: sus[x["from"]].append((n, o, x["type"], x["value"], r["outputs"].get(o)))
                first = False
    print(dict(st), "values checked", checked, "wrong", wrong)
    for k, v in sorted(sus.items(), key=lambda x: -len(x[1])):
        print("%4d  %s" % (len(v), k))
        for s in v[:2]: print("        %s %s %s\n          expected %s\n          actual   %s" % (*s[:3], str(s[3])[:200], str(s[4])[:200]))
    if broken:
        tot, bad = collections.Counter(), collections.Counter()
        for n in act:
            for u in exp.get(n, {}).get("used", []): tot[u] += 1; bad[u] += n in broken
        print("broken:", broken[:a.show]); print("  most over-represented:", ", ".join("%s %d/%d" % (u, bad[u], tot[u]) for u in sorted(tot, key=lambda u: -bad[u] / tot[u])[:10]))


if __name__ == "__main__":
    main()
