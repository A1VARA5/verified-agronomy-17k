# PIPELINE

How `manifesta/verified-agronomy-17k` was built, stage by stage, with the inputs, the
outputs and the row counts at each boundary. Every command below runs from the repository
root.

Only stage 4 needs anything outside the standard library. `verify.py` needs nothing at all.

```
pipeline/agri_calc.py        the calculation core          (stage 1, a library)
pipeline/gen_agri.py         18,900 candidate rows          (stage 2)
pipeline/test_agri_calc.py   26 assertions vs sources       (stage 3)
   near-duplicate removal    18,900 -> 17,199               (stage 4, see below)
pipeline/check_agri.py       audit of the finished file     (stage 5)
```

---

## Stage 1. The calculation core

**File:** `pipeline/agri_calc.py`
**Inputs:** none, it is a library
**Outputs:** none, it is imported by stages 2, 3 and 5

Every formula and every constant in this file is taken from a named published source, and
the citation sits in the module docstring beside the function that uses it. The sources:

| Tag | Source | What it fixes |
|---|---|---|
| `[FAO56]` | [FAO Irrigation and Drainage Paper 56](https://www.fao.org/4/x0490e/x0490e00.htm) | ETc = ETo × Kc |
| `[NDAWN]` | [NDSU NDAWN corn GDD](https://ndawn.ndsu.nodak.edu/help-corn-growing-degree-days.html) | GDD = ((Tmax+Tmin)/2) − 50°F, Tmax capped at 86°F, Tmin floored at 50°F |
| `[NDAWNW]` | [NDSU NDAWN wheat GDD](https://ndawn.ndsu.nodak.edu/help-wheat-growing-degree-days.html) | wheat base 32°F |
| `[CORNELL]` | [Cornell CSS412](https://courses.cit.cornell.edu/css412/mod3/ext_m3_pg6.htm) | P = 0.437 × P₂O₅, K = 0.83 × K₂O |
| `[WSU]` | [WSU fertilizer calculations](https://s3.wp.wsu.edu/uploads/sites/2076/2014/11/Veg-Crops-Lesson-X-Fertilizer-calculations.pdf) | lb product = lb nutrient / (%nutrient/100) |
| `[PIONEER]` | [Pioneer moisture shrink](https://www.pioneer.com/us/agronomy/moisture_shrink.html) | shrink factor = 100/(100 − Mf) |
| `[OSU]` | [OSU bushels and test weights](https://cfaes.osu.edu/fact-sheet/bushels-test-weights-and-calculations) | corn 56 lb/bu, standard moisture 15.5% |
| `[PURDUE]` | [Purdue grain test weight](https://extension.entm.purdue.edu/newsletters/pestandcrop/article/grain-test-weight-considerations-for-corn/) | TW_dry = ((100 − MC_dry)/(100 − MC_wet)) × TW_wet |

Nothing here was written from memory. The one time I did work from memory, the P₂O₅ to
elemental P factor came out 0.436 and the Cornell reference says 0.437. Stage 3 is why that
did not ship.

---

## Stage 2. Generate the candidate pool

**File:** `pipeline/gen_agri.py`
**Input:** none, generation is from seeded pseudorandomness
**Output:** `dataset/agri_pool.jsonl`, **18,900 rows**

```bash
python pipeline/gen_agri.py --n 18000 --out dataset/agri_pool.jsonl
```

Ten family generators, weighted, each producing scenarios in the same five-step shape:

1. invent a scenario deterministically, from a `random.Random` seeded by the first 64 bits
   of `sha256(row_id)`, so the same id always produces the same row
2. compute the answer with the cited calculator from stage 1
3. **re-derive the same answer a second, independent way, and drop the row if the two
   disagree**, for example pushing a fertiliser rate back through the label analysis, or
   re-summing a nutrient balance, or a dimensional round-trip
4. bounds-check the headline number against agronomic plausibility
5. emit a worked solution that honours one uniform output contract

The verification method used at step 3 is written onto the row as `verified_by`, which is
why the manifest can account for all 17,199 rows across nine named methods rather than
asserting "verified" as a flag.

The output contract is the same on every row:

```
The final answer is $\boxed{ANSWER}$.
```

with the unit inside the box. It makes the corpus machine-gradable without an LLM judge.

**The refusal family, `f_refusal`, is 10% of the weight.** Those rows are constructed to be
unanswerable, and they carry real but irrelevant detail on purpose so plausible context
cannot stand in for the input the calculation actually requires. The answer is `cannot be
determined without <the missing input>` and the solution names the input.

Exact-duplicate questions are rejected inside this stage, so `agri_pool.jsonl` already has
no two identical questions.

---

## Stage 3. Check every calculator against its source

**File:** `pipeline/test_agri_calc.py`
**Input:** `pipeline/agri_calc.py`
**Output:** 26 PASS lines and `RESULT: 0 failed`, exit code 0

```bash
python pipeline/test_agri_calc.py
```

Each of the 26 assertions compares a calculator against a **worked example that the cited
source published**, not against itself and not against my own arithmetic. Anyone can open
the referenced page and read the same number:

- WSU publishes "50 × 100 / 46 = 108.7 lbs urea". `product_rate(50, 46)` must return 108.7.
- Pioneer publishes a shrink factor of 1.1834 to 15.5% moisture. `shrink_factor(15.5)` must
  return 1.1834.
- Cornell publishes P = 0.437 × P₂O₅. `p2o5_to_p(100)` must return 43.7.
- NDAWN caps corn Tmax at 86°F and floors Tmin at 50°F. A 95°F / 45°F day must give 18.0
  with both clamps applied.

This is the stage that caught the 0.436 constant. Run it before stage 2, not after: a wrong
constant found here costs nothing, and found after generation costs the whole pool.

---

## Stage 4. Near-duplicate removal

**Input:** `dataset/agri_pool.jsonl`, 18,900 rows
**Output:** `dataset/agri_trainset.jsonl`, **17,199 rows**
**Method:** MinHash-LSH on the question text, greedy first-wins, **Jaccard threshold 0.85**
**Removed:** **1,701 rows**

Stage 2 already rejects exact duplicate questions. This pass removes the near ones: the
same calculation with a swapped crop name or a rounded input, which inflates a row count
without adding anything a model can learn from. Removals by family:

| Family | Removed |
|---|---:|
| fertilizer | 1,088 |
| irrigation | 403 |
| grain | 135 |
| livestock | 22 |
| economics | 20 |
| seeding | 17 |
| spraying | 12 |
| refusal | 4 |
| **Total** | **1,701** |

Fertiliser and irrigation dominate because those two families have the smallest space of
genuinely distinct scenarios: a rate calculation is a product name, a nutrient target and
an area, and the combinations collide fast.

**Stated plainly: I did not preserve this pass as a script.** It ran as a one-off and the
file is gone, so the four scripts in `pipeline/` are the generator, the calculator core and
the two verification layers, and not this. Rather than reconstruct something and present it
as the code that ran, the audit record is
[`evidence/neardup_removed_ids.json`](evidence/neardup_removed_ids.json): all 1,701 removed
ids, the threshold, the per-family counts and the row counts either side. `verify.py`
check 4 reads that file and check 13 confirms the surviving 17,199 rows are what shipped.
That is a real gap in reproducibility and the removed-id list is what closes it.

The 17,199 published rows are `agri_pool.jsonl` with those 1,701 ids removed, in the same
order.

---

## Stage 5. Audit the finished file

**File:** `pipeline/check_agri.py`
**Input:** the published file, either `.jsonl` or `.parquet`
**Output:** six audit blocks and `RESULT: 0 failed`

```bash
python pipeline/check_agri.py dataset/agri_trainset.jsonl

# or straight off the published artifact
pip install pyarrow
curl -sLO https://huggingface.co/datasets/manifesta/verified-agronomy-17k/resolve/main/data/train-00000-of-00001.parquet
python pipeline/check_agri.py train-00000-of-00001.parquet
```

This re-checks the output file without trusting anything stage 2 did, and adds the one
check the generator cannot run on itself: **the arithmetic written into the worked solution
must actually produce the stated result.**

The expressions in the solutions are chained, for example `5000 x 78 / 84.5 = 4615.38`, so
the parser evaluates the whole left-hand side left to right. Matching only the last binary
operator produces thousands of false positives, which is worth saying because it is the
mistake that makes this kind of check look like it passed when it did not.

On the published 17,199 rows this reports **25,324 expressions checked, 0 inconsistent**.

> **The 30,710 figure in earlier notes was measured on the 18,900-row pre-dedup pool.** The
> published file gives 25,324. 25,324 is the correct number for the artifact anyone can
> download, and it is what the card, this repo and `verify.py` all say.

The other five blocks: structure and unique ids, the boxed answer equals the `answer` field
on every row, agronomic plausibility bounds per family, the refusal slice (all 1,796 refuse,
all name their missing input, none marked gradable, no answerable row refuses), and the
composition tables that `evidence/build_manifest.json` records.

---

## What was published, and where

| Artifact | Location |
|---|---|
| 17,199 rows, parquet | `data/train-00000-of-00001.parquet` on the [HF dataset](https://huggingface.co/datasets/manifesta/verified-agronomy-17k) |
| 17,199 rows, jsonl and csv | `extras/` on the same repo |
| The four scripts above | `build/` on the same repo, byte identical to `pipeline/` here |
| Build manifest | `extras/build_manifest.json`, byte identical to `evidence/build_manifest.json` here |
| Blueprint | `extras/BLUEPRINT.md`, and [BLUEPRINT.md](BLUEPRINT.md) here |
| Kaggle mirror | [aivarasnavardauskas/verified-agronomy-17k](https://www.kaggle.com/datasets/aivarasnavardauskas/verified-agronomy-17k) |

`verify.py` checks 11 and 12 SHA-256 the manifest and all four scripts against the
published copies, so "byte identical" above is a claim the badge re-tests every day rather
than a claim you have to take on trust.

---

## Then the training run

The 17,199 rows went into Adaption as dataset `5b8890d0-96eb-433a-9f70-ae1d3dc1743f`.
17,028 rows were ingested. Adaptive Data lifted quality from 5.0 to 8.4, grade C to B.
AutoScientist then trained a LoRA on `google/gemma-3-4b-it` with domain and diversity
expansion enabled, which took the training set to about 28,069 rows.

The recipe was edited by hand rather than accepting the default: **n_epochs 1 to 3, and
learning rate 1e-5 to 1e-4.**

**The adapted model scored 46 against the base model's 54.** The full account, including
the 66 optimizer steps, the five clipped steps and the monotonic eval loss that bought
nothing, is in [README.md](README.md#the-training-result-straight) and on the
[model card](https://huggingface.co/manifesta/adaption_agronomy_calc_problems).
