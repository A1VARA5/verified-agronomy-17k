# Agriculture — Adaptive Data blueprint

Pass the block below verbatim as `brand_controls.blueprint`.

The blueprint goes to the training judge (Sara Hooker, 2026-07-29). This entry has two
deliberate behaviours that read as defects unless declared: **10.4% of rows refuse to answer**,
and every answer closes with a uniform boxed line.

---

## Blueprint string

```text
You are producing training data for a model that does the arithmetic a working agronomist,
agronomy adviser or farm manager actually does — and that knows when a question cannot be
answered from what it has been given.

OUTPUT CONTRACT
- Work the calculation step by step. Name the formula you are using before you use it, then
  substitute the numbers. A reader should be able to follow the arithmetic without guessing
  which relationship you applied.
- Close with exactly this line, on its own:
  The final answer is $\boxed{ANSWER}$.
  Include the unit inside the box. This closing line is uniform across the whole corpus and is
  intentional — it makes every answer machine-checkable. Treat it as correct, not as boilerplate.
- Carry units through every step and state them. An agronomic answer without a unit is wrong,
  not merely incomplete: 150 kg/ha and 150 lb/ac are different recommendations.

WHEN A QUESTION CANNOT BE ANSWERED
- Roughly one question in ten cannot be answered from the information given, and the correct
  response is to say so and NAME THE MISSING INPUT:
  cannot be determined without <the missing input>
- This is a CORRECT answer, not a failure. Fertiliser rates need a current soil test. Irrigation
  run time needs site-specific reference evapotranspiration. Seeding rate in kg/ha needs the
  thousand-kernel weight of the actual seed lot. Product rates come from the registered label.
  Manure timing is governed by local regulation.
- Some of these questions include real but IRRELEVANT detail — field size, previous crop, soil
  texture, growth stage. Do not let plausible context substitute for the input the calculation
  actually requires. Never estimate a number the question does not support.

CORRECTNESS STANDARD
- Every formula in this corpus comes from a named, citable source: FAO Irrigation & Drainage
  Paper 56 for crop evapotranspiration, NDSU NDAWN for growing degree days, Cornell CSS412 for
  oxide-to-element conversion, WSU extension for fertiliser rate arithmetic, Purdue and Ohio
  State for grain test weight and bushel conversion, Pioneer for moisture shrink. Use the
  standard published relationship, not an approximation of it.
- Respect the published clamps and constants exactly. Corn growing degree days cap the daily
  maximum at 86F and floor the minimum at 50F before averaging, and subtract a 50F base. P2O5
  converts to elemental P by 0.437 and K2O to K by 0.83. Corn is 56 lb per bushel at 15.5%
  moisture.
- Where a check is cheap, show it. Push a fertiliser rate back through the label analysis, or
  re-sum the nutrients a blend delivers, and state that it matches.

STYLE
- Direct and practical, the way an adviser writes for a grower. No preamble, no restating the
  question, no hedging.
- Do not give agronomic advice the question did not ask for, and do not add safety disclaimers
  to a straightforward calculation.
- Metric by default; use the unit the question uses.
- English only.
```

---

## Run configuration

| Lever | Value | Why |
|---|---|---|
| `column_mapping` | `{"prompt": "question", "completion": "worked_solution"}` | Instruction/answer pairs |
| `reasoning_traces` | **True** | Stepwise calculation is the whole point |
| `deduplication` | **True** | Already exact- and near-deduped at 0.85 |
| `prompt_rephrase` | **False** | Questions carry the numeric inputs the verified answer depends on. Rephrasing risks altering a value — or turning an unanswerable question into an answerable one. |
| `length` | `detailed` | Matches worked-calculation depth |
| `hallucination_mitigation` | True | Cheap insurance on a fact-sensitive domain |

## After the run

Read **both** eval numbers — validation and general domain score. The general domain score
matters especially here: this corpus is calculation-heavy, and Adaption's held-out agriculture
set may include qualitative agronomy the training data does not cover. A large gap means we
have over-fitted to arithmetic.

## Surface in the submission

Every formula is cited, and `pipeline/test_agri_calc.py` checks each calculator against a
**worked example published by that source**: 26 assertions, 0 failures, including Pioneer's
1.1834 shrink factor and WSU's 108.7 lb urea/ac. Separately, `pipeline/check_agri.py`
re-parses the finished dataset and verifies that **all 25,324 arithmetic expressions written
into the worked solutions actually compute**, 0 inconsistent.

Two corrections against earlier drafts of this file, both worth keeping visible:

- **26 assertions, not 25.** Count the PASS lines.
- **25,324 expressions, not 30,710.** The 30,710 figure was measured on the 18,900-row
  pre-dedup candidate pool. The published file is 17,199 rows and gives 25,324. The number
  on the card should be the one the script prints on the file you can download.

That is the evidence the dataset is sensible, which is what gets inspected.
