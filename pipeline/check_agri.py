"""
check_agri.py — independent audit of the generated agronomy dataset.

The generator verifies each row as it builds it. This re-checks the OUTPUT FILE without
trusting any of that, and adds a check the generator cannot do on itself: the arithmetic
written into the worked solution must actually produce the stated final answer.

Point it at the published artifact and it audits exactly what was released:

    python build/check_agri.py train-00000-of-00001.parquet   # needs pyarrow
    python build/check_agri.py agri_trainset.jsonl

On the published 17,199 rows this reports 25,324 arithmetic expressions checked and
0 inconsistent. The 30,710 figure quoted in earlier notes was measured on the 18,900-row
pre-dedup candidate pool, which is not the file that shipped.
"""
from __future__ import annotations
import json, re, sys, os, math
from collections import Counter
sys.path.insert(0, os.path.dirname(__file__))
sys.stdout.reconfigure(encoding="utf-8")
import agri_calc as A

PATH = sys.argv[1] if len(sys.argv) > 1 else "dataset/agri_pool.jsonl"
if PATH.endswith(".parquet"):
    import pyarrow.parquet as pq
    rows = pq.read_table(PATH).to_pylist()
else:
    rows = [json.loads(l) for l in open(PATH, encoding="utf-8") if l.strip()]
FAILS = []


def check(name, ok, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    if not ok:
        FAILS.append(name)


print("=" * 74)
print(f"AGRONOMY DATASET AUDIT — {len(rows):,} rows")
print("=" * 74)

# ---------- structure ----------
print("\n[1] STRUCTURE")
check("no empty question/solution",
      all(r["question"].strip() and r["worked_solution"].strip() for r in rows))
check("ids unique", len({r["id"] for r in rows}) == len(rows))
qs = Counter(r["question"].strip().lower() for r in rows)
dupq = sum(v - 1 for v in qs.values() if v > 1)
check("no duplicate questions", dupq == 0, f"{dupq} dupes")
check("every row ends with a boxed final answer",
      all(r["worked_solution"].rstrip().endswith("$.") and "\\boxed" in r["worked_solution"]
          for r in rows))

# ---------- boxed answer must equal the answer field ----------
print("\n[2] BOXED ANSWER == answer FIELD")
BOX = re.compile(r"\\boxed\{(.*)\}\$\.\s*$", re.S)
mism = []
for r in rows:
    m = BOX.search(r["worked_solution"].rstrip())
    if not m or m.group(1).strip() != str(r["answer"]).strip():
        mism.append(r["id"])
check("boxed content matches the answer field", not mism, f"{len(mism)} mismatched")
for i in mism[:3]:
    print("      ", i)

# ---------- the worked solution's own arithmetic ----------
print("\n[3] SOLUTION ARITHMETIC IS INTERNALLY CONSISTENT")
# Steps contain CHAINED expressions ("5000 x 78 / 84.5 = 4615.38"), so evaluate the
# whole left-hand side left-to-right. Matching only the last binary operator produces
# thousands of false positives.
NUMP = r"-?[\d,]+(?:\.\d+)?"
CHAIN = re.compile(rf"({NUMP})((?:\s*[x*/+\-]\s*{NUMP})+)\s*=\s*({NUMP})")
TERM = re.compile(rf"([x*/+\-])\s*({NUMP})")
bad, checked = [], 0
for r in rows:
    for first, rest, res in CHAIN.findall(r["worked_solution"]):
        try:
            acc = float(first.replace(",", ""))
            z = float(res.replace(",", ""))
        except ValueError:
            continue
        ok = True
        for op, v in TERM.findall(rest):
            try:
                y = float(v.replace(",", ""))
            except ValueError:
                ok = False
                break
            if op in "x*":
                acc *= y
            elif op == "/":
                if y == 0:
                    ok = False
                    break
                acc /= y
            elif op == "+":
                acc += y
            else:
                acc -= y
        if not ok:
            continue
        checked += 1
        # steps print rounded values, so allow for display rounding
        if abs(acc - z) > max(0.02, abs(acc) * 0.005):
            bad.append((r["id"], f"{first}{rest} = {res} (actually {acc:.4f})"))
check(f"arithmetic written in the steps holds ({checked:,} expressions checked)",
      not bad, f"{len(bad)} inconsistent")
for i, e in bad[:5]:
    print(f"       {i}: {e}")

# ---------- plausibility bounds ----------
print("\n[4] AGRONOMIC PLAUSIBILITY")
NUM = re.compile(r"-?[\d,]+(?:\.\d+)?")
bounds = {
    "fertilizer": (0, 5000, "kg/ha of product"),
    "seeding": (0.1, 500, "kg/ha of seed"),
    "irrigation": (0, 3000, "hours"),
    "degree_days": (0, 2000, "GDD"),
}
oob = []
for r in rows:
    fam = r["family"]
    if fam not in bounds:
        continue
    lo, hi, _ = bounds[fam]
    m = NUM.search(str(r["answer"]).replace(",", ""))
    if not m:
        continue
    try:
        v = float(m.group(0))
    except ValueError:
        continue
    if not (lo <= v <= hi):
        oob.append((r["id"], fam, v))
check("headline answers inside agronomic bounds", not oob, f"{len(oob)} out of range")
for i, f, v in oob[:5]:
    print(f"       {i} [{f}] = {v}")

check("no NaN / inf in answers",
      not any(t in str(r["answer"]).lower() for r in rows for t in ("nan", "inf")))

# ---------- refusal slice ----------
print("\n[5] REFUSAL SLICE")
ref = [r for r in rows if r["family"] == "refusal"]
REFUSE = re.compile(r"cannot be determined", re.I)
check(f"all {len(ref)} refusal rows actually refuse",
      all(REFUSE.search(r["answer"]) for r in ref))
check("every refusal names the missing input",
      all("missing input is" in r["worked_solution"] for r in ref))
check("refusal rows are NOT marked exactly gradable",
      all(not r["exactly_gradable"] for r in ref))
nonref = [r for r in rows if r["family"] != "refusal"]
leak = [r for r in nonref if REFUSE.search(str(r["answer"]))]
check("no answerable row refuses", not leak, f"{len(leak)} leaked")
print(f"  refusal share: {100*len(ref)/len(rows):.1f}%")

# ---------- composition ----------
print("\n[6] COMPOSITION")
for k, v in Counter(r["family"] for r in rows).most_common():
    print(f"    {k:14s} {v:6,d}  ({100*v/len(rows):4.1f}%)")
g = sum(1 for r in rows if r["exactly_gradable"])
print(f"  exactly gradable: {g:,} ({100*g/len(rows):.1f}%)")
print(f"  citations: {dict(Counter(r['citation'] for r in rows).most_common(4))}")
print(f"  verification methods: {dict(Counter(r['verified_by'] for r in rows))}")
L = sorted(len(r["question"]) + len(r["worked_solution"]) for r in rows)
print(f"  length: median {L[len(L)//2]} p90 {L[int(len(L)*.9)]} max {L[-1]}")

print("\n" + "=" * 74)
print(f"RESULT: {len(FAILS)} failed" + (": " + ", ".join(FAILS) if FAILS else " — all green"))
print("=" * 74)
