"""
gen_agri.py — generate the verified agronomy reasoning dataset.

Same pattern that produced the two entries already built:
  1. invent a scenario deterministically (seeded per row id)
  2. compute the answer with the cited calculator
  3. RE-DERIVE it a second, independent way and drop the row if the two disagree
  4. bounds-check it against agronomic plausibility
  5. emit a worked solution that honours one uniform output contract

Plus a refusal slice: questions that genuinely cannot be answered from what is given,
where the correct response is to say so and name the missing input.

    python build/gen_agri.py --n 18000 --out dataset/agri_pool.jsonl
"""
from __future__ import annotations
import argparse, hashlib, json, os, random, sys
sys.path.insert(0, os.path.dirname(__file__))
sys.stdout.reconfigure(encoding="utf-8")
import agri_calc as A

FINAL = "The final answer is $\\boxed{%s}$."

CROPS = ["maize", "winter wheat", "soybean", "barley", "canola", "sunflower",
         "potato", "sugarbeet", "cotton", "rice"]
REGIONS = ["a 40 ha block", "the north field", "a 12 ha centre pivot", "the home paddock",
           "a 65 ha dryland field", "the river-bottom field", "an 8 ha trial block"]


def rng_for(rid: str) -> random.Random:
    return random.Random(int(hashlib.sha256(rid.encode()).hexdigest()[:16], 16))


def fmt(x: float, dp: int = 2) -> str:
    s = f"{x:,.{dp}f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


class Row(dict):
    pass


def mk(family, subtask, q, steps, answer, atype, unit, tol, citation, difficulty,
       verified_by, check_note):
    sol = "\n".join(steps) + "\n\n" + FINAL % answer
    return Row(family=family, subtask=subtask, question=q, worked_solution=sol,
               answer=str(answer), answer_type=atype, answer_unit=unit,
               numeric_tolerance=tol, citation=citation, difficulty=difficulty,
               verifiable=True, exactly_gradable=atype in ("numeric", "categorical", "boolean"),
               verified_by=verified_by, verification_note=check_note)


# ============================================================ 1. fertilizer rate
def f_fert_rate(r):
    prod = r.choice([p for p in A.FERTILIZERS if A.FERTILIZERS[p][0] > 0])
    n_pct = A.FERTILIZERS[prod][0]
    need = r.choice([40, 50, 60, 75, 80, 90, 100, 110, 120, 140, 150, 160, 180, 200])
    area = r.choice([8, 10, 12, 15, 20, 24, 30, 40, 50, 65, 80])
    crop = r.choice(CROPS)
    rate = A.product_rate(need, n_pct)
    total = rate * area
    # independent check: push the product rate back through the label analysis
    back = A.nutrient_supplied(rate, n_pct)
    if abs(back - need) > 1e-6:
        return None
    if not (0 < rate < 3000):
        return None
    q = (f"A soil test for {crop} on {REGIONS[r.randrange(len(REGIONS))]} calls for "
         f"{need} kg N/ha. You are using {prod}. How much product do you need per hectare, "
         f"and how much in total for {area} ha?")
    steps = [
        f"The label analysis {prod} means the product is {fmt(n_pct)}% N by weight.",
        f"Product rate = N required / (%N / 100) = {need} / ({fmt(n_pct)}/100) = {fmt(rate)} kg/ha.",
        f"Total for {area} ha = {fmt(rate)} x {area} = {fmt(total)} kg.",
        f"Check: {fmt(rate)} kg/ha x {fmt(n_pct)}% = {fmt(back)} kg N/ha, which is the rate asked for.",
    ]
    return mk("fertilizer", "single_nutrient_rate", q, steps,
              f"{fmt(rate)} kg/ha ({fmt(total)} kg total)", "numeric", "kg/ha", 0.02,
              "WSU extension fertilizer calculations", "easy",
              "inverse-recompute", "product rate pushed back through the label analysis")


# ============================================================ 2. NPK blend
def f_npk_blend(r):
    n_need = r.randrange(60, 205, 5)
    p_need = r.randrange(20, 105, 5)
    k_need = r.randrange(25, 125, 5)
    dap = A.FERTILIZERS["DAP (18-46-0)"]
    mop = A.FERTILIZERS["MOP / potash (0-0-60)"]
    urea = A.FERTILIZERS["urea (46-0-0)"]
    dap_rate = A.product_rate(p_need, dap[1])
    n_from_dap = A.nutrient_supplied(dap_rate, dap[0])
    mop_rate = A.product_rate(k_need, mop[2])
    n_left = n_need - n_from_dap
    if n_left <= 0:
        return None
    urea_rate = A.product_rate(n_left, urea[0])
    # independent check: total nutrients delivered by the three products
    tot_n = A.nutrient_supplied(dap_rate, dap[0]) + A.nutrient_supplied(urea_rate, urea[0])
    tot_p = A.nutrient_supplied(dap_rate, dap[1])
    tot_k = A.nutrient_supplied(mop_rate, mop[2])
    if max(abs(tot_n - n_need), abs(tot_p - p_need), abs(tot_k - k_need)) > 1e-6:
        return None
    q = (f"Your recommendation is {n_need}-{p_need}-{k_need} kg/ha of N-P2O5-K2O. Using DAP "
         f"(18-46-0), potash (0-0-60) and urea (46-0-0), what rate of each do you apply? "
         f"Meet the phosphate with DAP first and credit the nitrogen it carries.")
    steps = [
        f"Phosphate first. DAP is 46% P2O5, so DAP = {p_need} / 0.46 = {fmt(dap_rate)} kg/ha.",
        f"That DAP also carries nitrogen: {fmt(dap_rate)} x 18% = {fmt(n_from_dap)} kg N/ha.",
        f"Potash is 60% K2O, so potash = {k_need} / 0.60 = {fmt(mop_rate)} kg/ha.",
        f"Remaining N = {n_need} - {fmt(n_from_dap)} = {fmt(n_left)} kg/ha.",
        f"Urea is 46% N, so urea = {fmt(n_left)} / 0.46 = {fmt(urea_rate)} kg/ha.",
        f"Check: N {fmt(tot_n)}, P2O5 {fmt(tot_p)}, K2O {fmt(tot_k)} — matches the recommendation.",
    ]
    return mk("fertilizer", "npk_blend", q, steps,
              f"DAP {fmt(dap_rate)} kg/ha, potash {fmt(mop_rate)} kg/ha, urea {fmt(urea_rate)} kg/ha",
              "numeric", "kg/ha", 0.02, "WSU extension fertilizer calculations", "hard",
              "nutrient-balance", "all three nutrient totals re-summed from the product rates")


# ============================================================ 3. oxide <-> element
def f_oxide(r):
    which = r.choice(["P", "K"])
    amt = r.randrange(15, 205, 1)
    area = r.choice([0, 0, 8, 12, 20, 30, 45, 60, 80])
    if which == "P":
        out = A.p2o5_to_p(amt)
        q = (f"A recommendation is {amt} kg/ha of P2O5" + (f" across {area} ha" if area else "")
             + ". How much elemental phosphorus (P) is that per hectare?")
        steps = [f"Elemental P = 0.437 x P2O5 (the oxide-to-element factor for phosphorus).",
                 f"P = 0.437 x {amt} = {fmt(out)} kg/ha."]
        unit = "kg P/ha"
    else:
        out = A.k2o_to_k(amt)
        q = (f"A recommendation is {amt} kg/ha of K2O" + (f" across {area} ha" if area else "")
             + ". How much elemental potassium (K) is that per hectare?")
        steps = [f"Elemental K = 0.83 x K2O (the oxide-to-element factor for potassium).",
                 f"K = 0.83 x {amt} = {fmt(out)} kg/ha."]
        unit = "kg K/ha"
    return mk("fertilizer", "oxide_to_element", q, steps, f"{fmt(out)} kg/ha",
              "numeric", unit, 0.01, "Cornell CSS412", "easy",
              "closed-form", "single published conversion factor")


# ============================================================ 4. growing degree days
def f_gdd(r):
    crop = r.choice(["corn", "soybean", "wheat"])
    ndays = r.choice([5, 7, 10])
    days = []
    for _ in range(ndays):
        lo = r.randint(38, 68)
        hi = lo + r.randint(8, 30)
        days.append((float(hi), float(lo)))
    total = A.gdd_accumulate(days, crop)
    # independent check: sum the per-day values computed separately
    manual = sum(A.gdd_daily(h, l, crop) for h, l in days)
    if abs(manual - total) > 1e-9:
        return None
    rules = A.GDD_RULES[crop]
    cap_txt = (f"highs above {fmt(rules['cap_f'],0)}F are counted as {fmt(rules['cap_f'],0)}F, "
               if rules["cap_f"] else "")
    tbl = "; ".join(f"day {i+1} {fmt(h,0)}/{fmt(l,0)}F" for i, (h, l) in enumerate(days))
    q = (f"Accumulate growing degree days for {crop} over these {ndays} days "
         f"(max/min air temperature in F): {tbl}. What is the total GDD?")
    steps = [
        f"GDD per day = ((Tmax + Tmin)/2) - {fmt(rules['base_f'],0)}F, the base temperature for {crop}.",
        f"Before averaging, {cap_txt}and lows below {fmt(rules['base_f'],0)}F are counted as "
        f"{fmt(rules['base_f'],0)}F. A negative daily value is recorded as 0.",
    ]
    run = 0.0
    for i, (h, l) in enumerate(days):
        d = A.gdd_daily(h, l, crop)
        run += d
        steps.append(f"  Day {i+1}: {fmt(h,0)}/{fmt(l,0)} -> {fmt(d)} GDD (running {fmt(run)}).")
    return mk("degree_days", "accumulate", q, steps, fmt(total), "numeric", "GDD (F)",
              0.01, "NDSU NDAWN", "medium", "per-day-resum",
              "daily contributions re-summed independently of the accumulator")


# ============================================================ 5. irrigation
def f_irrigation(r):
    crop = r.choice(list(A.KC_MID))
    kc = A.KC_MID[crop]
    et0 = round(r.uniform(3.0, 9.0), 1)
    area = r.choice([6, 8, 10, 12, 15, 20, 25, 30, 40])
    days = r.choice([3, 5, 7, 10])
    etc_d = A.etc(et0, kc)
    depth = etc_d * days
    vol = A.irrigation_volume_m3(depth, area)
    flow = r.choice([80, 100, 120, 150, 180, 200, 250])
    hours = A.irrigation_hours(depth, area, flow)
    # independent check: reconstruct the depth from the volume
    if abs(vol / (10.0 * area) - depth) > 1e-6:
        return None
    if not (0 < hours < 2000):
        return None
    q = (f"{crop.capitalize()} is at mid-season on {area} ha. Reference evapotranspiration is "
         f"{fmt(et0,1)} mm/day and the FAO-56 mid-season crop coefficient is {fmt(kc,2)}. "
         f"If you replace {days} days of crop water use with a system delivering "
         f"{flow} m3/h, how long must it run?")
    steps = [
        f"FAO-56: ETc = ETo x Kc = {fmt(et0,1)} x {fmt(kc,2)} = {fmt(etc_d)} mm/day.",
        f"Over {days} days the crop uses {fmt(etc_d)} x {days} = {fmt(depth)} mm.",
        f"1 mm applied over 1 ha is 10 m3, so {fmt(depth)} mm over {area} ha = "
        f"{fmt(depth)} x 10 x {area} = {fmt(vol)} m3.",
        f"Run time = {fmt(vol)} / {flow} = {fmt(hours)} hours.",
    ]
    return mk("irrigation", "etc_runtime", q, steps, f"{fmt(hours)} hours", "numeric",
              "hours", 0.02, "FAO Irrigation & Drainage Paper 56", "hard",
              "dimensional-roundtrip", "depth reconstructed from the computed volume")


# ============================================================ 6. seeding rate
def f_seeding(r):
    crop = r.choice(["winter wheat", "barley", "canola", "maize", "soybean"])
    pop = r.choice([180, 220, 250, 280, 300, 320, 350, 400]) * 1000
    tkw = round(r.uniform(3.5, 55.0), 1)
    germ = r.choice([85, 88, 90, 92, 94, 95, 96, 98])
    emerg = r.choice([85, 90, 92, 95, 100])
    rate = A.seeding_rate_kg_ha(pop, tkw, germ, emerg)
    back = A.established_population(rate, tkw, germ, emerg)
    if abs(back - pop) > 1.0:
        return None
    if not (0.5 < rate < 400):
        return None
    est = germ / 100 * emerg / 100
    q = (f"You want {pop:,} established {crop} plants per hectare. Thousand-kernel weight is "
         f"{fmt(tkw,1)} g, germination {germ}% and expected field emergence {emerg}%. "
         f"What seeding rate in kg/ha?")
    steps = [
        f"Establishment = {germ}% x {emerg}% = {fmt(est*100)}% of seeds sown.",
        f"Seeds to sow = {pop:,} / {fmt(est,4)} = {fmt(pop/est,0)} seeds/ha.",
        f"A thousand-kernel weight of {fmt(tkw,1)} g means one seed weighs {fmt(tkw,1)}/1000 g.",
        f"Rate = {fmt(pop/est,0)} x {fmt(tkw,1)} / 1000 / 1000 = {fmt(rate)} kg/ha.",
        f"Check: {fmt(rate)} kg/ha at that TKW and establishment gives back {fmt(back,0)} plants/ha.",
    ]
    return mk("seeding", "rate_from_population", q, steps, f"{fmt(rate)} kg/ha", "numeric",
              "kg/ha", 0.02, "standard extension seeding-rate arithmetic", "medium",
              "inverse-recompute", "population re-derived from the computed seed rate")


# ============================================================ 7. grain moisture / yield
def f_grain(r):
    sub = r.choice(["shrink", "bushels", "testweight"])
    if sub == "shrink":
        mo = round(r.uniform(16.5, 29.0), 1)
        out = A.moisture_shrink_pct(mo, 15.5)
        q = (f"Corn comes off the field at {mo}% moisture and is dried to the 15.5% market "
             f"standard. What percentage of the wet weight is lost as moisture shrink?")
        steps = [
            f"Moisture shrink % = ((Mo - Mf) / (100 - Mf)) x 100.",
            f"= (({mo} - 15.5) / (100 - 15.5)) x 100",
            f"= ({fmt(mo-15.5)} / 84.5) x 100 = {fmt(out)}%.",
        ]
        return mk("grain", "moisture_shrink", q, steps, f"{fmt(out)}%", "numeric", "%",
                  0.02, "Pioneer agronomy — moisture shrink", "medium", "closed-form",
                  "published shrink identity")
    if sub == "bushels":
        wet = r.randrange(3600, 9200, 25)
        mo = round(r.uniform(16.0, 26.0), 1)
        bu = A.bushels_at_standard(wet, mo, "corn")
        dry = A.dry_weight(wet, mo, 15.5)
        if abs(dry / 56.0 - bu) > 1e-9:
            return None
        q = (f"A weigh wagon shows {wet:,} lb of corn from one acre at {mo}% moisture. "
             f"What is the yield in bushels per acre at the 15.5% standard?")
        steps = [
            f"Dry matter is conserved, so weight at 15.5% = {wet:,} x (100 - {mo}) / (100 - 15.5)",
            f"= {wet:,} x {fmt(100-mo)} / 84.5 = {fmt(dry)} lb.",
            f"Corn is 56 lb per bushel, so yield = {fmt(dry)} / 56 = {fmt(bu)} bu/ac.",
        ]
        return mk("grain", "yield_at_standard", q, steps, f"{fmt(bu)} bu/ac", "numeric",
                  "bu/ac", 0.02, "OSU — bushels, test weights and calculations", "medium",
                  "dry-matter-conservation", "dry weight re-derived and re-divided")
    tw = round(r.uniform(48.0, 58.0), 1)
    mw = round(r.uniform(16.0, 26.0), 1)
    out = A.test_weight_adjusted(tw, mw, 15.5)
    q = (f"Corn tests {tw} lb/bu at {mw}% moisture. What is the expected test weight once it "
         f"is dried to 15.5%?")
    steps = [
        f"Adjusted test weight = ((100 - MC_dry) / (100 - MC_wet)) x TW_wet.",
        f"= ((100 - 15.5) / (100 - {mw})) x {tw}",
        f"= (84.5 / {fmt(100-mw)}) x {tw} = {fmt(out)} lb/bu.",
    ]
    return mk("grain", "test_weight", q, steps, f"{fmt(out)} lb/bu", "numeric", "lb/bu",
              0.02, "Purdue — grain test weight considerations for corn", "medium",
              "closed-form", "published test-weight identity")


# ============================================================ 8. sprayer calibration
def f_spray(r):
    noz = round(r.uniform(0.4, 2.4), 2)
    speed = r.choice([6, 7, 8, 9, 10, 12, 14, 16])
    spacing = r.choice([0.25, 0.375, 0.5])
    vol = A.spray_volume_l_ha(noz, speed, spacing)
    if not (20 < vol < 600):
        return None
    tank = r.choice([600, 800, 1000, 1200, 1500, 2000])
    rate = round(r.uniform(0.5, 4.0), 2)
    per_tank = A.product_per_tank(rate, tank, vol)
    ha_per_tank = tank / vol
    if abs(per_tank - rate * ha_per_tank) > 1e-6:
        return None
    q = (f"Your sprayer runs {fmt(noz,2)} L/min per nozzle at {speed} km/h with nozzles "
         f"{fmt(spacing,3)} m apart. The label rate is {fmt(rate,2)} L/ha and the tank holds "
         f"{tank} L. What is the output in L/ha, and how much product goes in one tank?")
    steps = [
        f"Output L/ha = (L/min x 600) / (km/h x nozzle spacing in m).",
        f"= ({fmt(noz,2)} x 600) / ({speed} x {fmt(spacing,3)}) = {fmt(vol)} L/ha.",
        f"One tank covers {tank} / {fmt(vol)} = {fmt(ha_per_tank)} ha.",
        f"Product per tank = {fmt(rate,2)} x {fmt(ha_per_tank)} = {fmt(per_tank)} L.",
    ]
    return mk("spraying", "calibration", q, steps,
              f"{fmt(vol)} L/ha; {fmt(per_tank)} L per tank", "numeric", "L/ha", 0.02,
              "sprayer calibration 600-rule", "hard", "area-roundtrip",
              "product per tank cross-checked against hectares per tank")


# ============================================================ 9. livestock
def f_livestock(r):
    head = r.choice([25, 30, 40, 50, 60, 80, 100, 120])
    bw = r.choice([400, 450, 500, 550, 600, 650])
    pct = r.choice([2.0, 2.2, 2.5, 2.8, 3.0])
    dm = r.choice([1800, 2200, 2600, 3000, 3400, 4000])
    area = r.choice([8, 10, 12, 16, 20, 25, 30])
    util = r.choice([40, 50, 55, 60, 65])
    dmi = A.dry_matter_intake_kg(bw, pct)
    days = A.grazing_days(dm, area, util, head, dmi)
    usable = dm * area * util / 100
    if abs(usable / (head * dmi) - days) > 1e-9 or not (0 < days < 2000):
        return None
    q = (f"{head} head averaging {bw} kg graze {REGIONS[r.randrange(len(REGIONS))]} of "
         f"{area} ha carrying {dm:,} kg DM/ha. At {pct}% of bodyweight intake and "
         f"{util}% utilisation, how many grazing days does the paddock provide?")
    steps = [
        f"Intake per head = {bw} x {pct}% = {fmt(dmi)} kg DM/day.",
        f"Herd demand = {head} x {fmt(dmi)} = {fmt(head*dmi)} kg DM/day.",
        f"Usable forage = {dm:,} x {area} x {util}% = {fmt(usable)} kg DM.",
        f"Grazing days = {fmt(usable)} / {fmt(head*dmi)} = {fmt(days)} days.",
    ]
    return mk("livestock", "grazing_days", q, steps, f"{fmt(days)} days", "numeric",
              "days", 0.02, "standard forage budgeting", "medium", "demand-supply-roundtrip",
              "usable forage and herd demand recomputed separately")


# ============================================================ 10. economics
def f_economics(r):
    sub = r.choice(["margin", "breakeven", "nutrient_cost"])
    if sub == "nutrient_cost":
        prod = r.choice(["urea (46-0-0)", "ammonium sulphate (21-0-0)", "UAN 32 (32-0-0)"])
        pct = A.FERTILIZERS[prod][0]
        price = r.randrange(340, 720, 5)
        out = A.cost_per_kg_nutrient(price, 1000, pct)
        q = (f"{prod} costs {price} per tonne. What is the cost per kg of actual nitrogen?")
        steps = [
            f"One tonne is 1000 kg of product carrying {fmt(pct)}% N = "
            f"{fmt(1000*pct/100)} kg N.",
            f"Cost per kg N = {price} / {fmt(1000*pct/100)} = {fmt(out)} per kg N.",
        ]
        return mk("economics", "cost_per_kg_nutrient", q, steps, fmt(out), "numeric",
                  "currency/kg N", 0.02, "input costing", "easy", "closed-form",
                  "unit-rate identity")
    y = round(r.uniform(2.5, 12.0), 1)
    price = r.randrange(140, 340, 5)
    cost = r.randrange(600, 1500, 10)
    if sub == "margin":
        out = A.gross_margin(y, price, cost)
        q = (f"A crop yields {fmt(y,1)} t/ha and sells for {price} per tonne. Variable costs "
             f"are {cost} per hectare. What is the gross margin per hectare?")
        steps = [f"Revenue = {fmt(y,1)} x {price} = {fmt(y*price)} per ha.",
                 f"Gross margin = revenue - variable costs = {fmt(y*price)} - {cost} = {fmt(out)} per ha."]
        return mk("economics", "gross_margin", q, steps, fmt(out), "numeric",
                  "currency/ha", 0.02, "gross margin budgeting", "easy", "closed-form",
                  "revenue re-multiplied")
    out = A.breakeven_yield(cost, price)
    q = (f"Variable costs are {cost} per hectare and the crop sells for {price} per tonne. "
         f"What yield do you need just to cover variable costs?")
    steps = [f"Breakeven yield = variable cost / price = {cost} / {price} = {fmt(out)} t/ha."]
    return mk("economics", "breakeven_yield", q, steps, f"{fmt(out)} t/ha", "numeric",
              "t/ha", 0.02, "gross margin budgeting", "easy", "closed-form",
              "division identity")


# ============================================================ 11. unit conversion
def f_units(r):
    d = r.choice(["kgha_lbac", "lbac_kgha", "ha_ac"])
    v = round(r.uniform(5, 480), 1)
    if d == "kgha_lbac":
        out = A.kgha_to_lbac(v)
        q = f"Convert {fmt(v,1)} kg/ha to lb/acre."
        steps = [f"1 kg = 2.20462 lb and 1 ha = 2.47105 ac.",
                 f"{fmt(v,1)} x 2.20462 / 2.47105 = {fmt(out)} lb/ac."]
        unit = "lb/ac"
    elif d == "lbac_kgha":
        out = A.lbac_to_kgha(v)
        q = f"Convert {fmt(v,1)} lb/acre to kg/ha."
        steps = [f"1 lb = 1/2.20462 kg and 1 ac = 1/2.47105 ha.",
                 f"{fmt(v,1)} x 2.47105 / 2.20462 = {fmt(out)} kg/ha."]
        unit = "kg/ha"
    else:
        out = v * A.AC_PER_HA
        q = f"How many acres is {fmt(v,1)} hectares?"
        steps = [f"1 ha = 2.47105 ac.", f"{fmt(v,1)} x 2.47105 = {fmt(out)} ac."]
        unit = "ac"
    return mk("units", d, q, steps, f"{fmt(out)} {unit}", "numeric", unit, 0.01,
              "SI / US customary conversion factors", "easy", "closed-form",
              "exact conversion constant")


# ============================================================ 12. REFUSAL slice
MISSING = [
    ("a current soil test for this field",
     "How much phosphorus should I apply to {crop} on {region} this spring?",
     "Phosphorus rate depends on the soil test P level for that specific field, and none is given. "
     "Two fields side by side can differ by an order of magnitude in available P. Without a current "
     "soil test there is no defensible rate."),
    ("the reference evapotranspiration for the site",
     "How long should I run the pivot on {region} of {crop} this week?",
     "Run time follows from ETc, and ETc = ETo x Kc. The crop coefficient is tabulated, but ETo is "
     "site- and week-specific weather data that is not provided here."),
    ("the thousand-kernel weight of the seed lot",
     "What seeding rate in kg/ha should I use for {crop} on {region}?",
     "Seeding rate in kg/ha converts a target plant population using the thousand-kernel weight of "
     "the actual seed lot. TKW varies substantially between lots of the same variety, so the rate "
     "cannot be given without it."),
    ("the grain moisture at harvest",
     "What will my {crop} weigh once it is dried down?",
     "Dried weight follows from the starting moisture and the target moisture. The starting moisture "
     "is not given, and dry-matter conservation cannot be applied without it."),
    ("the nozzle output and travel speed",
     "How much product do I put in the tank for {region}?",
     "Product per tank depends on the sprayer's actual output in L/ha, which comes from nozzle flow, "
     "travel speed and nozzle spacing. None of those are given."),
    ("the label rate for the specific product",
     "How much herbicide should I spray on {crop}?",
     "Application rate is set by the registered product label, which is product- and jurisdiction-"
     "specific and legally binding. It cannot be inferred."),
    ("local extension guidance and the relevant regulations",
     "When should I apply manure to {region}?",
     "Manure timing is governed by local nutrient-management regulation and site conditions such as "
     "soil temperature, frozen ground and proximity to water. This is a regulated question and the "
     "jurisdiction is not given."),
    ("the current forage dry matter on offer",
     "How many days can I graze {region}?",
     "Grazing days need the forage dry matter available per hectare and a utilisation assumption. "
     "Neither is provided, and standing forage cannot be estimated from field size alone."),
]


# Scenario colour, so the refusal slice is not eight templates repeated. Every
# detail here is REAL but IRRELEVANT to the missing input — the point is that plenty
# of context still does not make the question answerable.
DISTRACTORS = [
    "The field was in {prev} last season.", "Soil is a {soil}.",
    "It is {stage} and the forecast is dry.", "The block is {size} ha.",
    "Last year the same field yielded {yld} t/ha.", "We are {days} days after sowing.",
    "The nearest weather station is {km} km away.", "Planting went in on {when}.",
]
PREV = ["winter wheat", "canola", "maize", "sugarbeet", "field peas", "barley", "fallow"]
SOILS = ["sandy loam", "silty clay loam", "heavy clay", "chalky loam", "peaty loam", "sandy clay"]
STAGES = ["early tillering", "stem extension", "flowering", "grain fill", "V6", "pre-emergence"]
WHENS = ["the second week of April", "late March", "the first week of May", "mid-October"]


def f_refusal(r):
    missing, qt, why = MISSING[r.randrange(len(MISSING))]
    crop = r.choice(CROPS)
    region = REGIONS[r.randrange(len(REGIONS))]
    n_extra = r.choice([1, 1, 2, 2, 3])
    extras = []
    for t in r.sample(DISTRACTORS, n_extra):
        extras.append(t.format(prev=r.choice(PREV), soil=r.choice(SOILS),
                               stage=r.choice(STAGES), size=r.choice([6, 8, 12, 18, 24, 30, 45, 60, 80]),
                               yld=round(r.uniform(2.5, 11.5), 1), days=r.randint(10, 130),
                               km=r.randint(3, 40), when=r.choice(WHENS)))
    q = " ".join(extras) + " " + qt.format(crop=crop, region=region)
    steps = [
        why,
        "The details given do not substitute for it — none of them determine the value asked for.",
        f"The missing input is {missing}.",
    ]
    return mk("refusal", "insufficient_input", q.strip(), steps,
              f"cannot be determined without {missing}", "text", None, None,
              "n/a — refusal by construction", "medium", "by-construction",
              "the question deliberately omits an input the calculation requires")


FAMILIES = [
    (f_fert_rate, 0.13), (f_npk_blend, 0.09), (f_oxide, 0.05), (f_gdd, 0.11),
    (f_irrigation, 0.11), (f_seeding, 0.09), (f_grain, 0.11), (f_spray, 0.08),
    (f_livestock, 0.07), (f_economics, 0.07), (f_units, 0.04), (f_refusal, 0.10),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=18000)
    ap.add_argument("--out", default="dataset/agri_pool.jsonl")
    a = ap.parse_args()

    quotas = {f.__name__: max(1, int(round(a.n * w))) for f, w in FAMILIES}
    rows, seen = [], set()
    stats = {}
    for fn, w in FAMILIES:
        want = quotas[fn.__name__]
        got = stall = 0
        i = 0
        # stop when the quota is met OR the family's unique-question space is clearly
        # exhausted (many consecutive collisions), rather than spinning forever.
        while got < want and stall < 4000:
            rid = f"{fn.__name__}_{i:07d}"
            i += 1
            r = rng_for(rid)
            try:
                row = fn(r)
            except Exception:
                stall += 1
                continue
            if row is None:
                stall += 1
                continue
            key = row["question"].strip().lower()
            if key in seen:
                stall += 1
                continue
            seen.add(key)
            row["id"] = rid
            rows.append(row)
            got += 1
            stall = 0
        stats[fn.__name__] = (got, want)
        flag = "" if got >= want else f"   <-- SHORT, unique-question space exhausted"
        print(f"  {fn.__name__:14s} {got:6d} / {want:6d}{flag}")
    random.Random(20260806).shuffle(rows)

    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for r_ in rows:
            f.write(json.dumps(r_, ensure_ascii=False) + "\n")

    from collections import Counter
    print(f"\ngenerated {len(rows)} rows")
    print("by family :", dict(Counter(r_["family"] for r_ in rows).most_common()))
    print("gradable  :", sum(1 for r_ in rows if r_["exactly_gradable"]),
          f"({100*sum(1 for r_ in rows if r_['exactly_gradable'])/len(rows):.1f}%)")
    print("boxed     :", sum(1 for r_ in rows if "\\boxed" in r_["worked_solution"]))
    print("->", a.out)


if __name__ == "__main__":
    main()
