import collections, re, sys
SW = {}
MOD = {"cmd": 0x100000, "shift": 0x20000, "option": 0x80000, "ctrl": 0x40000, "fn": 0x800000}
def names(f): return "+".join(k for k, v in MOD.items() if f & v) or "none"
for v in ("base", "pr"):
    res, cur, sweep = collections.OrderedDict(), None, collections.OrderedDict()
    src = "APP"
    notes = collections.Counter()
    for line in open(f"out/{v}.log", errors="replace"):
        line = line.rstrip()
        if line.startswith("MARK   note"): notes[line[12:]] += 1; continue
        if line.startswith("MARK "): cur = line[5:]; continue
        if line.startswith("INFO"): print(v, line); continue
        m = re.match(r"(TAP|APP) t=(\d+) kc=(\d+) flags=0x([0-9a-f]+)", line)
        if not m or not cur: continue
        s, t, kc, fl = m[1], int(m[2]), int(m[3]), int(m[4], 16)
        if cur.startswith("SWEEP"):
            if s == "TAP" and t in (10, 11): sweep.setdefault(cur, []).append((t, kc, hex(fl & ~0x20000000)))
            continue
        if s == "TAP" and t == 10 and kc == 8:
            name = re.sub(r" \d+ want", " want", cur)
            res.setdefault(name, collections.OrderedDict()).setdefault(cur, []).append(names(fl))
    print(f"\n=== {v}: flags on each key-down of 'c' as seen at the session tap")
    for name, runs in res.items():
        print(f"  {name:45} {dict(collections.Counter(' , '.join(r) for r in runs.values()))}")
    for n, c in notes.most_common(6): print("   note", c, n)
    SW[v] = sweep
b, p = SW["base"], SW["pr"]
diff = [(k, b.get(k), p.get(k)) for k in b if b.get(k) != p.get(k)]
print(f"\n=== sweep: {len(b)} base / {len(p)} pr combinations, {len(diff)} differ")
for d in diff[:80]: print("  ", *d)
