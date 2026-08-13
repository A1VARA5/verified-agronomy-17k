# Verified Agronomy, 17,199 rows

[![verify](https://github.com/A1VARA5/verified-agronomy-17k/actions/workflows/verify.yml/badge.svg)](https://github.com/A1VARA5/verified-agronomy-17k/actions/workflows/verify.yml)
[![dataset](https://img.shields.io/badge/%F0%9F%A4%97%20dataset-verified--agronomy--17k-2a78d6)](https://huggingface.co/datasets/manifesta/verified-agronomy-17k)
[![weights](https://img.shields.io/badge/%F0%9F%A4%97%20weights-adaption__agronomy__calc__problems-2a78d6)](https://huggingface.co/manifesta/adaption_agronomy_calc_problems)
[![kaggle](https://img.shields.io/badge/Kaggle-mirror-20beff)](https://www.kaggle.com/datasets/aivarasnavardauskas/verified-agronomy-17k)
[![licence](https://img.shields.io/badge/licence-CC0--1.0-1baf7a)](LICENSE)

This is the build pipeline, the evidence files and the verification script behind
[`manifesta/verified-agronomy-17k`](https://huggingface.co/datasets/manifesta/verified-agronomy-17k),
a dataset of source-cited agronomy calculations built for the Adaption AutoScientist
Challenge, Agriculture category.

The idea it is built around: agronomy questions look like general knowledge and are
actually arithmetic with domain constants. Get a constant wrong and the answer is
confidently, precisely wrong. So every formula in this corpus is traced to a citable
published source, and every calculator is checked against a worked example that source
published. **1,796 of the 17,199 questions, 10.4%, cannot be answered at all**, and the
correct response names the missing input instead of estimating it.

## Check it yourself, do not take the README's word for it

```bash
git clone https://github.com/A1VARA5/verified-agronomy-17k
cd verified-agronomy-17k
python verify.py
```

No install step. `verify.py` is standard library only and runs on Python 3.9 or newer. It
runs 22 checks against the evidence files shipped here, against the scripts in `pipeline/`
and against the live published artifacts, and prints a pass or fail line for each one. Use
`--offline` for the eight checks that need no network. The same script runs in GitHub
Actions on every push and once a day on a schedule, which is what the badge at the top of
this file reports.

What it checks:

| | Check |
|---|---|
| 1 | the build manifest ships here, parses, and is 1,596 bytes |
| 2 | the family table sums to 17,199, refusal is 1,796, that is 10.4%, 15,403 are exactly gradable |
| 3 | nine named verification methods cover all 17,199 rows with none left over |
| 4 | the near-duplicate pass: 18,900 in, 1,701 removed at MinHash Jaccard 0.85, 17,199 out, every removed id listed |
| 5 | 26 calculators match a worked example **published by the source each one cites** |
| 6 | the constant that check caught: P₂O₅ to elemental P is 0.437, not the 0.436 I started with |
| 7 | every calculation family names a source in the manifest, and the counts sum to 17,199 |
| 8 | the training state: 66 optimizer steps, 5 clipped, peak learning rate 1e-4 |
| 9 | the published dataset really holds 17,199 rows and 15 columns, from `datasets-server.huggingface.co` |
| 10 | the licence is `cc0-1.0`, the field is **populated rather than empty**, and the Hub indexes it |
| 11 | the manifest here is byte identical to the published copy, by SHA-256 |
| 12 | all four build scripts here are byte identical to the published copies, by SHA-256 |
| 13 | 25,324 arithmetic expressions inside the published solutions, re-evaluated, 0 inconsistent |
| 14 | 1,796 published rows refuse, every one names its missing input, and no answerable row refuses |
| 15 | every published row carries a citation, and every calculation family names a real source |
| 16 | the weights download, HTTP 200, and their exact byte size |
| 17 | the base model resolves HTTP 200, and the string the export wrote does not |
| 18 | `adapter_config.json` declares the corrected base and preserves the original verbatim |
| 19 | the published `trainer_state.json` is byte identical to the copy in `evidence/` |
| 20 | the Kaggle dataset mirror answers HTTP 200 to a logged out fetch and shows CC0 |
| 21 | the Kaggle model mirror answers HTTP 200 to a logged out fetch |
| 22 | the live interface answers HTTP 200 |

## The numbers

| | |
|---|---:|
| Rows | 17,199 |
| Calculation families | 10, including refusal |
| Unanswerable on purpose | 1,796 (10.4%) |
| Exactly gradable | 15,403 (89.6%) |
| Calculators checked against a published worked example | 26 |
| Arithmetic expressions re-evaluated in the published file | 25,324 |
| Inconsistent expressions | 0 |
| Rows containing third-party text | 0 |

| Family | Rows | Share |
|---|---:|---:|
| Fertiliser rates and NPK blends | 3,772 | 21.9% |
| Growing degree days | 1,980 | 11.5% |
| Grain moisture and test weight | 1,845 | 10.7% |
| **Unanswerable** | **1,796** | **10.4%** |
| Seeding rate | 1,603 | 9.3% |
| Irrigation ETc | 1,577 | 9.2% |
| Sprayer calibration | 1,428 | 8.3% |
| Farm economics | 1,240 | 7.2% |
| Forage budgeting | 1,238 | 7.2% |
| Unit conversion | 720 | 4.2% |

## The two-layer verification, and the error it caught

**Layer 1. Do the formulas match the sources they cite?**
`pipeline/test_agri_calc.py` runs 26 assertions, and each one compares a calculator against
a worked example that its cited source published. Not against itself, and not against my
own arithmetic.

| Check | Source | Published value | Ours |
|---|---|---|---|
| 50 lb N/ac via urea 46-0-0 | WSU extension | 108.7 lb urea/ac | 108.7 |
| Moisture shrink factor to 15.5% | Pioneer | 1.1834 | 1.1834 |
| P from P₂O₅ | Cornell CSS412 | × 0.437 | × 0.437 |
| Corn GDD, 95°F high and 45°F low | NDSU NDAWN | 18.0, both clamps applied | 18.0 |
| ETc = ETo × Kc | FAO-56 | identity | identity |

I checked every calculator against a worked example published by the source it cites, and
that caught a constant I had wrong. **P₂O₅ converts to elemental P by 0.437, not 0.436.**
I had 0.436 in my head. Citing a source is not evidence you implemented it correctly.
Matching the source's own number is, and that one digit would otherwise have propagated
into thousands of fertiliser rows.

**Layer 2. Does the arithmetic written into the solutions actually compute?**
`pipeline/check_agri.py` re-parses the published file, pulls out every chained arithmetic
expression in the worked solutions, evaluates each one independently and compares it to
what the solution claims. **25,324 expressions on the published 17,199 rows, 0
inconsistent.**

One correction I want on the record: an earlier version of the dataset card quoted
**30,710** expressions. That number was real but it was measured on the 18,900-row
candidate pool, before near-duplicate removal. The file that shipped is 17,199 rows and
gives **25,324**. The card and this repo both say 25,324 now, and check 13 re-derives it
from the file you can download.

Every row also passed a generator-time check appropriate to its family. Nine methods,
covering all 17,199 rows with none left over: closed-form 3,765, inverse-recompute 3,704,
dimensional-roundtrip 1,577, area-roundtrip 1,428, demand-supply-roundtrip 1,238,
per-day-resum 1,980, dry-matter-conservation 932, nutrient-balance 779, by-construction
1,796.

## Sources for every constant

| Citation | Rows | Source |
|---|---:|---|
| WSU extension fertilizer calculations | 2,880 | [PDF](https://s3.wp.wsu.edu/uploads/sites/2076/2014/11/Veg-Crops-Lesson-X-Fertilizer-calculations.pdf) |
| NDSU NDAWN | 1,980 | [corn GDD](https://ndawn.ndsu.nodak.edu/help-corn-growing-degree-days.html), [wheat GDD](https://ndawn.ndsu.nodak.edu/help-wheat-growing-degree-days.html) |
| Refusal by construction, no formula | 1,796 | not applicable |
| Standard extension seeding-rate arithmetic | 1,603 | target population, TKW, germination, emergence |
| FAO Irrigation and Drainage Paper 56 | 1,577 | [FAO-56](https://www.fao.org/4/x0490e/x0490e00.htm) |
| Sprayer calibration, 600-rule | 1,428 | L/ha = L/min × 600 / (km/h × m) |
| Standard forage budgeting | 1,238 | intake, utilisation, grazing days |
| Gross margin budgeting | 1,043 | yield × price minus cost |
| OSU bushels, test weights and calculations | 932 | [fact sheet](https://cfaes.osu.edu/fact-sheet/bushels-test-weights-and-calculations) |
| Cornell CSS412 | 892 | [fertilizer module](https://courses.cit.cornell.edu/css412/mod3/ext_m3_pg6.htm) |
| Purdue, grain test weight for corn | 805 | [newsletter](https://extension.entm.purdue.edu/newsletters/pestandcrop/article/grain-test-weight-considerations-for-corn/) |
| SI and US customary conversion factors | 720 | definitional |
| Input costing | 197 | cost per kg of nutrient |
| Pioneer agronomy, moisture shrink | 108 | [article](https://www.pioneer.com/us/agronomy/moisture_shrink.html) |
| **Total** | **17,199** | |

The citation is a column on every row, not a line in this README. Check 15 confirms every
published row carries one, that each of the nine calculation families names a real source,
and that refusal rows correctly declare no formula rather than claiming one.

## The refusal slice

Fertiliser rate needs a current soil test. Irrigation run time needs site-specific
reference evapotranspiration. Seeding rate in kg/ha needs the thousand-kernel weight of the
actual seed lot. Product rates come off the registered label. Manure timing is set by local
regulation.

Those 1,796 questions carry real but irrelevant detail on purpose: field size, previous
crop, soil texture, growth stage. The trap is that plausible context looks like it should
be enough.

> *"The block is 18 ha. How many days can I graze the home paddock?"*
> → `cannot be determined without the current forage dry matter on offer`

Field size is genuinely relevant to grazing days and still does not determine them. Check
14 confirms all 1,796 refuse, all name the missing input, none are marked exactly gradable,
and no answerable row refuses.

## Licensing, CC0, and the field is populated

Every row was generated by `pipeline/gen_agri.py`. No third-party corpus was read, no text
was scraped, no images are involved. So there is no attribution chain to inherit and no
share-alike term to propagate, and CC0-1.0 is not a relicensing of anyone else's work.

| Source | Rows | Licence |
|---|---:|---|
| Generated for this dataset | 17,199 | CC0-1.0 |
| Third-party text, scraped content or images | 0 | not applicable |

Formulas are a separate question from text. Facts are not copyrightable, but a fact still
has to come from somewhere and be checkable, which is what the citation column is for.

Check 10 reads `cardData.license` off the Hub API and asserts it is `cc0-1.0` and that the
field is populated rather than an empty list, and check 20 confirms the Kaggle mirror shows
the same licence. The two published copies agree, and the check fails loudly if they stop
agreeing.

## Reproducing it, end to end

Five stages, detail in [PIPELINE.md](PIPELINE.md).

```bash
pip install -r requirements.txt   # only stage 4 needs anything outside the standard library

# 1. the calculation core, imported by everything else. No entry point of its own.
#    pipeline/agri_calc.py

# 2. generate the candidate pool, deterministic, seeded per row id
python pipeline/gen_agri.py --n 18000 --out dataset/agri_pool.jsonl

# 3. check every calculator against its source's published worked example
python pipeline/test_agri_calc.py

# 4. near-duplicate removal, MinHash Jaccard 0.85, 18,900 -> 17,199
#    see PIPELINE.md, and evidence/neardup_removed_ids.json for the removed ids

# 5. audit the finished file: arithmetic, bounds, refusals, composition
python pipeline/check_agri.py dataset/agri_trainset.jsonl
```

Stages 1, 2, 3 and 5 are deterministic. Every scenario is generated from a per-row RNG
seeded by SHA-256 of the row id, so the same command reproduces the same rows.

`verify.py` needs none of this. It is standard library only, so checking the claims never
requires trusting the dependency tree that produced them.

## The training result, straight

**The adapted model scored 46 against the base model's 54. It went backwards.** That is a
regression, not a tie and not a win, and it is the first thing this section should say.

| | |
|---|---|
| Base model | `google/gemma-3-4b-it` |
| Trained model | `adaption_gemma_3_4b_it_agronomy_calc_problems_587e58e3` |
| Rows generated | 17,199 |
| Rows ingested by Adaption | 17,028 |
| Training set after domain and diversity expansion | about 28,069 rows |
| AutoScientist score | **46 adapted against 54 base** |
| Adaptive Data quality | 5.0 to 8.4, **+68.0% relative**, grade C to B, percentile 7.2 to 31.5 |

Two numbers, two different measurements. **The +68.0% is the improvement in the data. The
46 against 54 is the model.** The data got substantially better and the model got worse.
Conflating those would be the easiest way to make this entry look better than it is.

### The mechanism, out of `trainer_state.json`

I edited the recipe by hand instead of accepting the platform default: **n_epochs raised
from 1 to 3, learning rate raised from 1e-5 to 1e-4**, on a Tiny AutoScientist (sub-10B)
base with domain and diversity expansion enabled. The hypothesis was that the two sibling
runs had been starved of optimizer steps, so more epochs at a higher rate should give the
adapter something to work with.

Here is what the run actually did, all of it re-derivable from
[`evidence/trainer_state.json`](evidence/trainer_state.json):

| | |
|---|---:|
| Optimizer steps | 66 |
| Epochs | 3 |
| Peak learning rate | 1.0e-4, reached at step 8 |
| Gradient norm range | 0.0795 to 2.6548 |
| `max_grad_norm` | 2 |
| **Steps whose gradient norm exceeded the threshold** | **5 of 66** |
| Which steps | 1, 2, 3, 4, 5 |
| Training loss | 1.644 at step 1, 0.973 at step 66 |
| Eval loss | 1.2917, 1.1639, 1.1239, 1.0999, 1.0919 |

Five steps clipped, and all five are the first five. The learning rate warmed from 0 to
1e-4 over eight steps, and the gradient blew past the clipping threshold before the warmup
finished: 2.65 at step 1, then 2.19, 2.06, 2.12, 2.06, and from step 6 onward it never went
above 2 again. So 7.6% of the update budget was spent on clipped, direction-only steps at
the point where the adapter was least constrained.

The loss curve after that is textbook. Training loss fell from 1.644 to 0.973 and eval loss
fell monotonically across all five evaluations, 1.2917 down to 1.0919. **It fell all the way
and the model still lost the head-to-head.** That is the useful part of this result: a
monotonic eval curve is not evidence the model got better at the task, it is evidence the
model got better at reproducing the training distribution. Three epochs at 1e-4 on 28,069
expanded rows taught it the corpus's answer format harder, and the judge preferred the base
model.

**The hypothesis was that more steps at a higher learning rate would help. It did not.** I
am recording that rather than quietly reporting the data-quality number instead, because a
card that documents a hypothesis that failed is more useful than one that hides it.

### The base model string, corrected

`adapter_config.json` shipped from the export declaring
`base_model_name_or_path: "togethercomputer/gemma-3-4b-it"`. That repository returns HTTP
401 to an anonymous client, which is what the Hub returns for a repo that is not there, so
nothing could resolve a base model from the artifact.

**Corrected 2026-08-13.** It now reads:

```json
"base_model_name_or_path": "google/gemma-3-4b-it",
"original_base_model_name_or_path": "togethercomputer/gemma-3-4b-it"
```

No weight changed. The original exported string stays in the same file so the artifact
remains auditable. Check 17 confirms the corrected name returns 200 and that the original
still does not, and check 18 confirms both strings are present in the published config.

```bash
curl -s -o /dev/null -w "%{http_code}\n" https://huggingface.co/api/models/google/gemma-3-4b-it          # 200
curl -s -o /dev/null -w "%{http_code}\n" https://huggingface.co/api/models/togethercomputer/gemma-3-4b-it # 401
```

## The live interface

**<https://manifestaagriculture.adaptionlabs.app/>**

A small web app on the trained model, so the refusal behaviour can be checked by hand
rather than taken on trust. Ask it something that needs a soil test it has not been given
and see whether it names the missing input or invents a rate.

## Limitations

- **It is arithmetic, not agronomy judgement.** This teaches a model to compute correctly
  and to refuse honestly. It does not teach what rate to *recommend*, which is a soil-test,
  variety, season and jurisdiction specific decision. That is exactly what the refusal
  slice says.
- **100% generated.** Realistic and internally verified, but not drawn from field records.
  There is no observational data here and no real farmer language.
- **Constants are largely North American and FAO conventions**: 56 lb/bu corn, 15.5% market
  moisture, Fahrenheit degree-day bases alongside metric rates. A model trained on this
  inherits those conventions.
- **Kc values are FAO-56 mid-season single coefficients.** Real scheduling uses
  stage-specific and often dual coefficients.
- **The 10.4% refusal share is a design choice.** A model trained on this may skew toward
  refusal. Downsample that family for a more answer-eager model.
- **Verification proves the arithmetic, not the agronomy.** Whether a given scenario is
  agronomically sensible was spot-checked by hand, not reviewed at 17,199-row scale.
- **No external decontamination.** No public agronomy benchmark exists to decontaminate
  against, so there is no contamination check to show. The set is internally exact- and
  near-deduplicated at MinHash 0.85 with 1,701 rows removed, and every removed id is listed
  in `evidence/neardup_removed_ids.json`.
- **The one-off near-duplicate script was not preserved.** The four scripts in `pipeline/`
  are the generator, the calculator core and the two verification layers. The dedup pass
  ran as a one-off and I did not keep it as a file, so the removed-id list is the audit
  record instead of the code. That is a real gap and check 4 is what makes the step
  auditable in spite of it.
- **The trained model lost to its base**, 46 to 54. The dataset has not been shown to
  improve a 4B model under this recipe.

## What is in this repository

```
verify.py                      22 checks, standard library only, the entry point
pipeline/
  agri_calc.py                 the calculation core, every formula cited to a source
  gen_agri.py                  scenario generation, seeded per row id, verify-then-emit
  test_agri_calc.py            layer 1: 26 calculators vs published worked examples
  check_agri.py                layer 2: re-evaluates the arithmetic in the finished file
evidence/
  build_manifest.json          composition, verification methods, citations, byte identical
                               to the copy published with the dataset
  neardup_removed_ids.json     the 1,701 ids removed by the near-duplicate pass
  trainer_state.json           the training run, byte identical to the published copy
BLUEPRINT.md                   the training blueprint, passed verbatim as brand_controls.blueprint
PIPELINE.md                    per-stage inputs, outputs and commands
requirements.txt               for the pipeline; verify.py needs none of it
LICENSE                        CC0 1.0 Universal
.github/workflows/verify.yml   runs verify.py on push, on pull request, and daily
```

## Links

- Dataset: <https://huggingface.co/datasets/manifesta/verified-agronomy-17k>
- Weights: <https://huggingface.co/manifesta/adaption_agronomy_calc_problems>
- Kaggle dataset: <https://www.kaggle.com/datasets/aivarasnavardauskas/verified-agronomy-17k>
- Kaggle model: <https://www.kaggle.com/models/aivarasnavardauskas/adaption_agro-b3684c92-06ce-42dc-863d-c2666a3f89d4>
- Live interface: <https://manifestaagriculture.adaptionlabs.app/>
- Built with Adaptive Data and AutoScientist by [Adaption](https://adaptionlabs.ai)

## Citation

```bibtex
@misc{verified_agronomy_17k,
  title  = {Verified Agronomy: 17,199 source-cited agricultural calculations with a refusal slice},
  author = {Aivaras Navardauskas},
  year   = {2026},
  url    = {https://huggingface.co/datasets/manifesta/verified-agronomy-17k}
}
```

## Licence

CC0 1.0 Universal, see [LICENSE](LICENSE). Every row was generated for this dataset, so
there is nothing to attribute and no restriction to pass on. Attribution is welcome and not
required.
