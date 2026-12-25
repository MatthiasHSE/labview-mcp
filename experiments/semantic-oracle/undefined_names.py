"""Names a composer script uses and nobody defines, per branch tip.

    python -B undefined_names.py upstream/main claude/some-topic ...

A topic branch cut out of a larger state can call a helper that lives in another branch. The tests
miss it where no test reaches the line: one branch passed all of them that way (2026-12-25).
Reads the files from git, so no checkout is needed. A finding ends with exit code 1.
"""
import builtins, re, subprocess, symtable, sys

FILES = ("aixml2vi.py", "vi2aixml.py", "resolve.py", "lvheap.py", "harvest_parts.py", "worker.py")
KNOWN = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__builtins__"}


def git(*args):
    return subprocess.run(("git",) + args, capture_output=True).stdout.decode("utf-8")


def undefined(src, name):
    top = symtable.symtable(src, name, "exec")
    defined = {s.get_name() for s in top.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()} | KNOWN
    used = {s.get_name() for s in top.get_symbols() if s.is_referenced()}

    def walk(table):
        for s in table.get_symbols():
            if s.is_declared_global() and s.is_assigned():
                defined.add(s.get_name())
            if s.is_global() and s.is_referenced():
                used.add(s.get_name())
        for child in table.get_children():
            walk(child)
    walk(top)
    methods = set(re.findall(r"\bself\.(\w+)\(", src)) - set(re.findall(r"def (\w+)\(", src))
    methods -= set(re.findall(r"(?m)(?:\bself\.|^    )(\w+)(?:, self\.\w+)* = ", src))      # an attribute, of the class too
    return sorted(used - defined) + sorted("self." + m for m in methods)


def main(branches):
    seen, bad = {}, 0
    for b in branches:
        for f in FILES:
            blob = git("rev-parse", "%s:scripts/aixml-pylabview/%s" % (b, f)).strip()
            if blob not in seen:
                seen[blob] = undefined(git("cat-file", "blob", blob), f)
            if seen[blob]:
                bad += 1
                print(b, f, ", ".join(seen[blob]))
    print("%d branches, %d files read, %d findings" % (len(branches), len(seen), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
