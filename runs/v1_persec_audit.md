# Review of the 46 per-section rules (Intuniv)

Run: `runs/v1_persec.json` (per-section, old rule types, Gemini 3.1 Flash-Lite).
Answer key: `gold/guanfacine_er_gold_v2.json` = **17 rules, Yannick's original 10-rule table split into single checks**
(the 8 "proposed" extras were dropped; `python build_gold.py --with-proposed` brings them back).
Label text: Intuniv SPL v44. Reviewed by hand, rule by rule. This is a first pass by Coco + Claude and still needs Yannick's sign-off.

## Summary

| What the rule is | Count |
|---|---|
| Matches a rule on the answer key | 16 |
| Duplicate of another extracted rule (same instruction, repeated in another label section) | 6 |
| Real label rule that is **not on the answer key** (key covers only Yannick's 10 rows) | 23 |
| From the label, but not about our patient (breastfeeding infant) | 1 |
| **Total** | **46** |

- **Answer-key rules found: 16 of 17** (auto-score said 15; #13 below is a match the scorer missed because of wording; it is a partial match).
  Only miss: `GUAN-2.2-target` (0.05–0.12 mg/kg/day), see "Misses". Old whole-label run: 8 of 17.
- **Real, distinct, relevant rules: 39 of 46 (85%).** The other 7 are 6 duplicates + 1 irrelevant.
- Only 16 of 46 match the key because the key is small (17 rules from 10 rows) and the label has more instructions than that.
  The 23 extra real rules include the weight-band table (#7–12), CYP3A4 "stopping" rules (#23, #26), and all of §5.2, §5.3, §8.6, §8.7.
- In the table below, rules marked "(proposed)" matched one of the dropped extras; they now count as N (real rule, not on key).
- The auto-score's "10 quote failures" are **not real**: those 10 rules come from §5.2, §5.3, §8.2, §8.6, §8.7, which are missing from the saved label copy (`data/intuniv_v44_sections.md`). The run checked them against the full label and all 46 passed.

## Why there are duplicates

The FDA label repeats itself on purpose. §2 (Dosage) says *what to do*; §5 (Warnings) explains the danger and **repeats the instruction**; §7 (Interactions) is a **summary of §2.7**; §2.4 repeats the age limits from §2.2.
The per-section method sends each subsection to the model separately, so the model can't see that it already made that rule from another section.
The old whole-label method saw everything at once, so it didn't repeat itself, but it also dropped whole sections (0 rules from §5).

| Duplicate | Same as | Label repeats it in |
|---|---|---|
| #4 `max_dose_children` (§2.2) | #15 (§2.4) | Table 1 note + §2.4 |
| #5 `max_dose_adolescents` (§2.2) | #16 (§2.4) | Table 1 note + §2.4 |
| #38 `taper_rebound_hypertension` (§5.4) | #17 (§2.5) | §2.5 + §5.4 |
| #39 `monitor_bp_hr_discontinuation` (§5.4) | #18 (§2.5) | §2.5 + §5.4 |
| #41 `intuniv_cyp3a4_inhibitor_interaction` (§7) | #21–22 (§2.7) | §2.7 table + §7 (vaguer: "consider a dose reduction" vs "half") |
| #42 `intuniv_cyp3a4_inducer_interaction` (§7) | #24–25 (§2.7) | §2.7 table + §7 (vaguer) |

Why it matters: without merging, one mistake by a doctor (e.g. tapering too fast) would be flagged twice.
Fix: a merge step after extraction that combines rules with the same type + same numbers and keeps both section citations.

Not counted as duplicates but worth knowing: some single label sentences were **split** into several rules on purpose:
Table 1 → 6 weight-band rules (#7–12), the §2.7 table → 6 rules (#21–26; the answer key splits it the same way), one §5.3 sentence → 4 rules (#34–37).

## Rule types: evidence for Yannick's point

**17 of 46 rules (37%) were typed `other`**, meaning the old type list had no slot for them. Two more got the wrong type.

| Rules | Old type given | Should be | In new v2 list? |
|---|---|---|---|
| #7–12 weight-band targets | other | dose_target_range | yes |
| #20 missed doses | other | missed_dose | yes |
| #19, #32, #33 tell patient / caregiver | other | counseling | yes |
| #13 stop IR guanfacine when switching | other | dose_conversion | yes (existed already) |
| #40 follow up after abrupt stop | other | required_monitoring | yes (existed already) |
| #14 no mg-for-mg switch | contraindication ✗ | dose_conversion | yes |
| #29, #36, #37 titrate slowly in at-risk patients | other | — | **no slot** (e.g. `caution_population`) |
| #45, #46 lower dose for kidney / liver problems | other | — | **no slot** (e.g. `organ_impairment_adjustment`) |
| #1 don't take with high-fat meals | contraindication ✗ | — | **no slot** (e.g. `administration`) |
| `GUAN-1-indication` (never extracted) | — | — | **no slot** (e.g. `indication`) |

So: the v2 type list would fix 13 of these 19. About 4 more types would cover the rest.
Next test: rerun with `--schema v2` and see whether `other` drops and whether the mg/kg target rule appears.

## Misses (gold rules not found)

- **`GUAN-2.2-target` (0.05–0.12 mg/kg/day).** The label says this **three times** (§2.2 text, Table 1 header, §2.4), and the model never made a rule from it. It made the 6 weight bands instead (same information in kg bands). Likely cause: the old type list had no "target range" type. Same issue Yannick found originally, now down to one rule.
- (Dropped from the key, but still not extracted: the §1 indication, ADHD ages 6–17. There is no "indication" type.)
- **Not on the answer key, also not extracted:** §2.4 "periodically re-evaluate long-term use."

## One meaning change to flag

#15 and #16 (§2.4) say "The **maximum** dose for children aged 6 to 12 is 4 mg/day", but the label says doses above 4 mg/day "have **not been evaluated**." Those mean different things: "not evaluated" means no evidence, not a hard limit.
The v2 schema has a `strength` field (`not_established`) for exactly this. In the checker, going above 4 mg should be flagged for a clinician to review, not marked as a violation.

## All 46, one by one

M = matches gold · D = duplicate · N = real rule not on answer key · X = not about our patient

| # | § | rule id | type | verdict | notes |
|---|---|---|---|---|---|
| 1 | 2.1 | no_high_fat_meals | contraindication | N | wrong type; hard to check from records |
| 2 | 2.2 | start_dose_1mg | start_dose | M | GUAN-2.2-start |
| 3 | 2.2 | titration_increment | titration_step | M | GUAN-2.2-titration |
| 4 | 2.2 | max_dose_children | dose_max | D | = #15 |
| 5 | 2.2 | max_dose_adolescents | dose_max | D | = #16 |
| 6 | 2.2 | max_dose_adjunctive | dose_max | M | GUAN-2.2-max-adjunctive |
| 7–12 | 2.2 | target_dose_* (6 weight bands) | other | M | together = GUAN-2.2-table1 (proposed); scorer missed it |
| 13 | 2.3 | discontinue_ir_guanfacine | other | M (partial) | GUAN-2.3-switch-retitrate; leaves out "then titrate per 2.2"; scorer missed it |
| 14 | 2.3 | no_mg_for_mg_substitution | contraindication | M | GUAN-2.3-no-mg-for-mg; wrong type |
| 15 | 2.4 | max_dose_children_6_12 | dose_max | M | GUAN-2.4-max-child; "maximum" overstates "not evaluated" |
| 16 | 2.4 | max_dose_adolescents_13_17 | dose_max | M | GUAN-2.4-max-adolescent; same |
| 17 | 2.5 | taper_intuniv | taper_required | M | GUAN-2.5-taper |
| 18 | 2.5 | monitor_bp_pulse_discontinuation | required_monitoring | M | GUAN-2.5-taper-monitor |
| 19 | 2.5 | consult_provider_discontinuation | other | M | GUAN-2.5-counsel (proposed) |
| 20 | 2.6 | missed_doses_reinitiation | other | M | GUAN-2.6-missed |
| 21 | 2.7 | inhibitor_starting | dose_conversion | M | GUAN-2.7-inhib-start |
| 22 | 2.7 | inhibitor_adding | dose_conversion | M | GUAN-2.7-inhib-add |
| 23 | 2.7 | inhibitor_stopping | dose_conversion | M | GUAN-2.7-inhib-stop (proposed) |
| 24 | 2.7 | inducer_starting | dose_conversion | M | GUAN-2.7-induc-start |
| 25 | 2.7 | inducer_adding | dose_conversion | M | GUAN-2.7-induc-add |
| 26 | 2.7 | inducer_stopping | dose_conversion | M | GUAN-2.7-induc-stop (proposed) |
| 27 | 4 | hypersensitivity_contraindication | contraindication | M | GUAN-4-hypersensitivity |
| 28 | 5.1 | monitor_bp_hr_initiation_titration | required_monitoring | M | GUAN-5.1-monitor |
| 29 | 5.1 | titrate_slowly_hypotension_history | other | N | no type slot |
| 30 | 5.1 | monitor_concomitant_antihypertensives | required_monitoring | M | GUAN-5.1-antihypertensive (proposed) |
| 31 | 5.2 | consider_additive_sedative_effects | drug_interaction | N | |
| 32 | 5.2 | caution_driving_heavy_equipment | other | N | counseling |
| 33 | 5.2 | avoid_alcohol | other | N | counseling |
| 34 | 5.3 | monitor_vital_signs_conduction | required_monitoring | N | 4 rules split from one sentence |
| 35 | 5.3 | monitor_vital_signs_sympatholytic | required_monitoring | N | |
| 36 | 5.3 | titrate_slowly_conduction | other | N | no type slot |
| 37 | 5.3 | titrate_slowly_sympatholytic | other | N | no type slot |
| 38 | 5.4 | taper_rebound_hypertension | taper_required | D | = #17 |
| 39 | 5.4 | monitor_bp_hr_discontinuation | required_monitoring | D | = #18 |
| 40 | 5.4 | follow_up_abrupt_discontinuation | other | M | GUAN-5.4-abrupt-followup (proposed) |
| 41 | 7 | intuniv_cyp3a4_inhibitor_interaction | drug_interaction | D | = #21–22, vaguer |
| 42 | 7 | intuniv_cyp3a4_inducer_interaction | drug_interaction | D | = #24–25, vaguer |
| 43 | 8.2 | monitor_lactation_symptoms | required_monitoring | X | about a breastfed infant, not our patient |
| 44 | 8.4 | min_age_intuniv | min_age | M | GUAN-8.4-min-age (proposed) |
| 45 | 8.6 | renal_impairment_dosage_adjustment | other | N | no type slot |
| 46 | 8.7 | hepatic_impairment_dosage_adjustment | other | N | no type slot |

## Decisions for Yannick

1. Should any of the 23 "N" rules be added to the answer key? (They're real label instructions; the key was built from the original 10-rule table, which didn't cover them.)
2. Agree on the 4 new types (caution_population, organ_impairment_adjustment, administration, indication), or fold them into existing ones?
3. Should rules about other people (#43) be dropped automatically (filter by "who is the rule about")?
