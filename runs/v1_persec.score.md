# Rule extraction score

- Recall, core gold (17): **16/17 = 94%**
- Recall, core + proposed (17): 16/17 = 94%
- v1 recall (original 10 compound rules, any part matched): 10/10 = 100%
- Precision, strict (matched to gold / all extracted): **16/46 = 35%**
- Precision, lenient (+ real label rules not in gold): 46/46 = 100%
- Quote-verification failures: **0** of 46

## Gold rules

| gold rule | tier | type | § | result | extracted | sim |
|---|---|---|---|---|---|---|
| GUAN-2.2-start | core | start_dose | 2.2 | matched | start_dose_1mg |  |
| GUAN-2.2-titration | core | titration_step | 2.2 | matched | titration_increment |  |
| GUAN-2.2-target | core | dose_target_range | 2.2 | missed |  |  |
| GUAN-2.4-max-child | core | dose_max | 2.4 | matched | max_dose_children_6_12 |  |
| GUAN-2.4-max-adolescent | core | dose_max | 2.4 | matched | max_dose_adolescents_13_17 |  |
| GUAN-2.2-max-adjunctive | core | dose_max | 2.2 | matched | max_dose_adjunctive |  |
| GUAN-2.3-no-mg-for-mg | core | dose_conversion | 2.3 | matched | no_mg_for_mg_substitution |  |
| GUAN-2.3-switch-retitrate | core | dose_conversion | 2.3 | matched | discontinue_ir_guanfacine |  |
| GUAN-2.5-taper | core | taper_required | 2.5 | matched | taper_intuniv |  |
| GUAN-2.5-taper-monitor | core | required_monitoring | 2.5 | matched | monitor_bp_pulse_discontinuation |  |
| GUAN-2.6-missed | core | missed_dose | 2.6 | matched | missed_doses_reinitiation |  |
| GUAN-2.7-inhib-start | core | drug_interaction | 2.7 | matched | inhibitor_starting |  |
| GUAN-2.7-inhib-add | core | drug_interaction | 2.7 | matched | inhibitor_adding |  |
| GUAN-2.7-induc-start | core | drug_interaction | 2.7 | matched | inducer_starting |  |
| GUAN-2.7-induc-add | core | drug_interaction | 2.7 | matched | inducer_adding |  |
| GUAN-5.1-monitor | core | required_monitoring | 5.1 | matched | monitor_bp_hr_initiation_titration |  |
| GUAN-4-hypersensitivity | core | contraindication | 4 | matched | hypersensitivity_contraindication |  |

## Extracted rules

| extracted | type | § | result | gold | quote ok |
|---|---|---|---|---|---|
| no_high_fat_meals | contraindication | 2.1 | valid_not_in_gold |  | True |
| start_dose_1mg | start_dose | 2.2 | matched | GUAN-2.2-start | True |
| titration_increment | titration_step | 2.2 | matched | GUAN-2.2-titration | True |
| max_dose_children | dose_max | 2.2 | valid_not_in_gold |  | True |
| max_dose_adolescents | dose_max | 2.2 | valid_not_in_gold |  | True |
| max_dose_adjunctive | dose_max | 2.2 | matched | GUAN-2.2-max-adjunctive | True |
| target_dose_25_33kg | other | 2.2 | valid_not_in_gold |  | True |
| target_dose_34_41kg | other | 2.2 | valid_not_in_gold |  | True |
| target_dose_41_49kg | other | 2.2 | valid_not_in_gold |  | True |
| target_dose_49_58kg | other | 2.2 | valid_not_in_gold |  | True |
| target_dose_58_91kg | other | 2.2 | valid_not_in_gold |  | True |
| target_dose_gt91kg | other | 2.2 | valid_not_in_gold |  | True |
| discontinue_ir_guanfacine | other | 2.3 | matched | GUAN-2.3-switch-retitrate | True |
| no_mg_for_mg_substitution | contraindication | 2.3 | matched | GUAN-2.3-no-mg-for-mg | True |
| max_dose_children_6_12 | dose_max | 2.4 | matched | GUAN-2.4-max-child | True |
| max_dose_adolescents_13_17 | dose_max | 2.4 | matched | GUAN-2.4-max-adolescent | True |
| taper_intuniv | taper_required | 2.5 | matched | GUAN-2.5-taper | True |
| monitor_bp_pulse_discontinuation | required_monitoring | 2.5 | matched | GUAN-2.5-taper-monitor | True |
| consult_provider_discontinuation | other | 2.5 | valid_not_in_gold |  | True |
| missed_doses_reinitiation | other | 2.6 | matched | GUAN-2.6-missed | True |
| inhibitor_starting | dose_conversion | 2.7 | matched | GUAN-2.7-inhib-start | True |
| inhibitor_adding | dose_conversion | 2.7 | matched | GUAN-2.7-inhib-add | True |
| inhibitor_stopping | dose_conversion | 2.7 | valid_not_in_gold |  | True |
| inducer_starting | dose_conversion | 2.7 | matched | GUAN-2.7-induc-start | True |
| inducer_adding | dose_conversion | 2.7 | matched | GUAN-2.7-induc-add | True |
| inducer_stopping | dose_conversion | 2.7 | valid_not_in_gold |  | True |
| hypersensitivity_contraindication | contraindication | 4 | matched | GUAN-4-hypersensitivity | True |
| monitor_bp_hr_initiation_titration | required_monitoring | 5.1 | matched | GUAN-5.1-monitor | True |
| titrate_slowly_hypotension_history | other | 5.1 | valid_not_in_gold |  | True |
| monitor_concomitant_antihypertensives | required_monitoring | 5.1 | valid_not_in_gold |  | True |
| consider_additive_sedative_effects | drug_interaction | 5.2 | valid_not_in_gold |  | True |
| caution_driving_heavy_equipment | other | 5.2 | valid_not_in_gold |  | True |
| avoid_alcohol | other | 5.2 | valid_not_in_gold |  | True |
| monitor_vital_signs_conduction | required_monitoring | 5.3 | valid_not_in_gold |  | True |
| monitor_vital_signs_sympatholytic | required_monitoring | 5.3 | valid_not_in_gold |  | True |
| titrate_slowly_conduction | other | 5.3 | valid_not_in_gold |  | True |
| titrate_slowly_sympatholytic | other | 5.3 | valid_not_in_gold |  | True |
| taper_rebound_hypertension | taper_required | 5.4 | valid_not_in_gold |  | True |
| monitor_bp_hr_discontinuation | required_monitoring | 5.4 | valid_not_in_gold |  | True |
| follow_up_abrupt_discontinuation | other | 5.4 | valid_not_in_gold |  | True |
| intuniv_cyp3a4_inhibitor_interaction | drug_interaction | 7 | valid_not_in_gold |  | True |
| intuniv_cyp3a4_inducer_interaction | drug_interaction | 7 | valid_not_in_gold |  | True |
| monitor_lactation_symptoms | required_monitoring | 8.2 | valid_not_in_gold |  | True |
| min_age_intuniv | min_age | 8.4 | valid_not_in_gold |  | True |
| renal_impairment_dosage_adjustment | other | 8.6 | valid_not_in_gold |  | True |
| hepatic_impairment_dosage_adjustment | other | 8.7 | valid_not_in_gold |  | True |