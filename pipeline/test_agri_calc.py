"""
test_agri_calc.py — check every calculator against a WORKED EXAMPLE published by the
source it cites. Citing a formula is not evidence you implemented it correctly; matching
the source's own numbers is.

    python build/test_agri_calc.py
"""
from __future__ import annotations
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
sys.stdout.reconfigure(encoding="utf-8")
import agri_calc as A

FAILS = []


def check(name, got, want, tol=1e-3, note=""):
    ok = abs(got - want) <= tol * max(1.0, abs(want))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}: got {got:.4f}, published {want:.4f}"
          + (f"   ({note})" if note else ""))
    if not ok:
        FAILS.append(name)


print("=" * 74)
print("AGRONOMY CALCULATORS vs PUBLISHED WORKED EXAMPLES")
print("=" * 74)

print("\n[fertilizer]  WSU / U.Delaware extension")
# "if you want to apply 50 pounds of nitrogen per acre, 50 x 100 / 46 = 108.7 lbs urea"
check("50 lb N/ac via urea 46-0-0", A.product_rate(50, 46), 108.7, 1e-3,
      "published 108.7 lb urea/ac")
check("inverse: 108.7 lb urea supplies N", A.nutrient_supplied(108.7, 46), 50.0, 1e-3)

print("\n[oxide -> element]  Cornell CSS412")
check("P from 100 lb P2O5", A.p2o5_to_p(100), 43.7, 1e-6, "P = 0.437 x P2O5")
check("K from 100 lb K2O", A.k2o_to_k(100), 83.0, 1e-6, "K = 0.83 x K2O")

print("\n[moisture shrink]  Pioneer")
# "the shrink factor of drying corn to 15.5 percent is 1.1834"
check("shrink factor to 15.5%", A.shrink_factor(15.5), 1.1834, 1e-4,
      "published 1.1834")
# %shrink = ((Mo-Mf)/(100-Mf))*100 ; 25% -> 15.5% = 9.5/84.5*100
check("%shrink 25% -> 15.5%", A.moisture_shrink_pct(25, 15.5), 11.2426, 1e-4)

print("\n[test weight]  Purdue")
# TW_dry = ((100-MC_dry)/(100-MC_wet)) x TW_wet ; 54 lb/bu at 20% dried to 15.5%
check("TW 54 lb/bu @20% -> 15.5%", A.test_weight_adjusted(54, 20, 15.5),
      (100 - 15.5) / (100 - 20) * 54, 1e-9, "identity from the published formula")

print("\n[growing degree days]  NDSU NDAWN")
# corn: cap high at 86F, floor low at 50F, base 50F
check("corn GDD hi 86 lo 50", A.gdd_daily(86, 50, "corn"), 18.0, 1e-9)
check("corn GDD hi 95 (capped to 86) lo 45 (floored to 50)",
      A.gdd_daily(95, 45, "corn"), 18.0, 1e-9, "both clamps applied")
check("corn GDD hi 70 lo 50", A.gdd_daily(70, 50, "corn"), 10.0, 1e-9)
check("corn GDD below base -> 0", A.gdd_daily(48, 40, "corn"), 0.0, 1e-9)
check("wheat GDD hi 60 lo 40 (base 32)", A.gdd_daily(60, 40, "wheat"), 18.0, 1e-9)

print("\n[irrigation]  FAO-56")
check("ETc = ETo 6.0 x Kc 1.20 (maize mid)", A.etc(6.0, 1.20), 7.2, 1e-9)
# 1 mm over 1 ha = 10 m3
check("25 mm over 12 ha -> m3", A.irrigation_volume_m3(25, 12), 3000.0, 1e-9,
      "1 mm/ha = 10 m3")
check("hours at 150 m3/h", A.irrigation_hours(25, 12, 150), 20.0, 1e-9)

print("\n[seeding]  round-trip against the inverse")
r = A.seeding_rate_kg_ha(target_pop_per_ha=300_000, tkw_g=45.0,
                         germination_pct=92.0, emergence_pct=95.0)
back = A.established_population(r, 45.0, 92.0, 95.0)
check("seeding rate -> established population round-trip", back, 300_000, 1e-6,
      f"rate {r:.2f} kg/ha")

print("\n[grain yield]  OSU")
# 5000 lb wet at 22% -> dry to 15.5% -> / 56 lb per bushel
expect = 5000 * (100 - 22) / (100 - 15.5) / 56
check("5000 lb @22% -> bu/ac @15.5%", A.bushels_at_standard(5000, 22, "corn"),
      expect, 1e-9, "56 lb/bu, std 15.5%")

print("\n[sprayer calibration]  600-rule identity")
# L/ha = L/min x 600 / (km/h x m) ; 1.2 L/min, 8 km/h, 0.5 m -> 180 L/ha
check("1.2 L/min, 8 km/h, 0.50 m spacing", A.spray_volume_l_ha(1.2, 8, 0.5), 180.0, 1e-9)
check("product per 1000 L tank at 2.0 L/ha", A.product_per_tank(2.0, 1000, 180),
      2.0 * 1000 / 180, 1e-9)

print("\n[livestock]")
check("DMI 2.5% of 600 kg", A.dry_matter_intake_kg(600, 2.5), 15.0, 1e-9)
check("grazing days", A.grazing_days(3000, 10, 50, 40, 15.0),
      3000 * 10 * 0.5 / (40 * 15.0), 1e-9)

print("\n[economics]")
check("gross margin 9.5 t/ha @ 210/t, cost 1150", A.gross_margin(9.5, 210, 1150),
      9.5 * 210 - 1150, 1e-9)
check("breakeven yield", A.breakeven_yield(1150, 210), 1150 / 210, 1e-9)
check("cost per kg N, 500/t urea", A.cost_per_kg_nutrient(500, 1000, 46),
      500 / (1000 * 0.46), 1e-9)

print("\n[unit conversions]")
check("100 kg/ha -> lb/ac", A.kgha_to_lbac(100), 100 * 2.20462262 / 2.47105381, 1e-9)
check("round-trip kg/ha", A.lbac_to_kgha(A.kgha_to_lbac(137.5)), 137.5, 1e-9)

print("\n" + "=" * 74)
print(f"RESULT: {len(FAILS)} failed" + (": " + ", ".join(FAILS) if FAILS else " — all match the published sources"))
print("=" * 74)
sys.exit(1 if FAILS else 0)
