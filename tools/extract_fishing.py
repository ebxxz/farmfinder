"""Extrahiert Angel-Loot pro Zone aus dem cMaNGOS-Classic-Dump -> kompaktes JSON."""
import gzip, json, re, sys

dump, out = sys.argv[1], sys.argv[2]
TUPLE = re.compile(r"\((-?\d+),(-?\d+),(-?[\d.]+),(\d+),(-?\d+),(\d+),(\d+),'(?:[^'\\]|\\.)*'\)")
fishing, ref, base = {}, {}, {}
names = {}
with gzip.open(dump, "rt", encoding="utf-8", errors="replace") as f:
    for line in f:
        if line.startswith("INSERT INTO `fishing_loot_template`"):
            for m in TUPLE.finditer(line):
                fishing.setdefault(int(m[1]), []).append(tuple(float(x) if i == 1 else int(x) for i, x in enumerate(m.groups()[1:7])))
        elif line.startswith("INSERT INTO `reference_loot_template`"):
            for m in TUPLE.finditer(line):
                ref.setdefault(int(m[1]), []).append(tuple(float(x) if i == 1 else int(x) for i, x in enumerate(m.groups()[1:7])))
        elif line.startswith("INSERT INTO `skill_fishing_base_level`"):
            for a, s in re.findall(r"\((\d+),(-?\d+)\)", line):
                base[int(a)] = int(s)

def resolve(rows, mult, acc, depth=0):
    """rows: (item, chance, group, mincountOrRef, maxcount, cond). MaNGOS-Gruppenlogik."""
    groups = {}
    for r in rows:
        groups.setdefault(r[2], []).append(r)
    for g, rs in groups.items():
        if g == 0:
            for item, ch, _, mc, mx, cond in rs:
                p = abs(ch) / 100 * mult
                if mc < 0:
                    if depth < 5 and -mc in ref:
                        resolve(ref[-mc], p * max(mx, 1), acc, depth + 1)
                else:
                    acc[item] = acc.get(item, 0) + p * ((mc + mx) / 2 if mx >= mc else mc)
        else:
            explicit = [r for r in rs if r[1] != 0]
            equal = [r for r in rs if r[1] == 0]
            rest = max(0.0, 100 - sum(abs(r[1]) for r in explicit))
            for item, ch, _, mc, mx, cond in rs:
                p = (abs(ch) if ch != 0 else rest / len(equal)) / 100 * mult
                if mc < 0:
                    if depth < 5 and -mc in ref:
                        resolve(ref[-mc], p, acc, depth + 1)
                else:
                    acc[item] = acc.get(item, 0) + p * ((mc + mx) / 2 if mx >= mc else mc)

result = {}
for area, rows in fishing.items():
    acc = {}
    resolve(rows, 1.0, acc)
    items = sorted(([i, round(c, 5)] for i, c in acc.items() if c >= 0.0005), key=lambda x: -x[1])
    if items:
        result[area] = {"skill": base.get(area), "items": items}
json.dump({"source": "cMaNGOS classic-db (GPL-3.0), fishing_loot_template + reference_loot_template",
           "zones": result}, open(out, "w"), separators=(",", ":"))
print(len(fishing), "Fishing-Einträge,", len(ref), "Referenztabellen ->", len(result), "Zonen")
