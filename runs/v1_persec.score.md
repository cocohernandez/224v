# Rule extraction score

- Recall, core gold (17): **15/17 = 88%**
- Recall, core + proposed (25): 21/25 = 84%
- v1 recall (original 10 compound rules, any part matched): 10/10 = 100%
- Precision, strict (matched to gold / all extracted): **21/46 = 46%**
- Precision, lenient (+ real label rules not in gold): 21/46 = 46%
- Quote-verification failures: **10** of 46 (consider_additive_sedative_effects, caution_driving_heavy_equipment, avoid_alcohol, monitor_vital_signs_conduction, monitor_vital_signs_sympatholytic, titrate_slowly_conduction, titrate_slowly_sympatholytic, monitor_lactation_symptoms, renal_impairment_dosage_adjustment, hepatic_impairment_dosage_adjustment)
- ⚠ 15 extracted rules unreviewed (run with --interactive to classify)

## Gold rules

| gold rule | tier | type | § | result | extracted | sim |
|---|---|---|---|---|---|---|
| GUAN-2.2-start | core | start_dose | 2.2 | matched | start_dose_1mg | 0.806 |
| GUAN-2.2-titration | core | titration_step | 2.2 | matched | titration_increment | 0.883 |
| GUAN-2.2-target | core | dose_target_range | 2.2 | missed |  |  |
| GUAN-2.2-table1 | proposed | dose_target_range | 2.2 | missed |  |  |
| GUAN-2.4-max-child | core | dose_max | 2.4 | matched | max_dose_children_6_12 | 0.891 |
| GUAN-2.4-max-adolescent | core | dose_max | 2.4 | matched | max_dose_adolescents_13_17 | 0.876 |
| GUAN-2.2-max-adjunctive | core | dose_max | 2.2 | matched | max_dose_adjunctive | 0.936 |
| GUAN-2.3-no-mg-for-mg | core | dose_conversion | 2.3 | matched | no_mg_for_mg_substitution | 0.597 |
| GUAN-2.3-switch-retitrate | core | dose_conversion | 2.3 | missed |  | 0.543 |
| GUAN-2.5-taper | core | taper_required | 2.5 | matched | taper_intuniv | 0.86 |
| GUAN-2.5-taper-monitor | core | required_monitoring | 2.5 | matched | monitor_bp_pulse_discontinuation | 0.936 |
| GUAN-2.5-counsel | proposed | counseling | 2.5 | matched | consult_provider_discontinuation | 0.662 |
| GUAN-2.6-missed | core | missed_dose | 2.6 | matched | missed_doses_reinitiation | 0.683 |
| GUAN-2.7-inhib-start | core | drug_interaction | 2.7 | matched | inhibitor_starting | 0.633 |
| GUAN-2.7-inhib-add | core | drug_interaction | 2.7 | matched | inhibitor_adding | 0.61 |
| GUAN-2.7-inhib-stop | proposed | drug_interaction | 2.7 | matched | inhibitor_stopping | 0.587 |
| GUAN-2.7-induc-start | core | drug_interaction | 2.7 | matched | inducer_starting | 0.633 |
| GUAN-2.7-induc-add | core | drug_interaction | 2.7 | matched | inducer_adding | 0.639 |
| GUAN-2.7-induc-stop | proposed | drug_interaction | 2.7 | matched | inducer_stopping | 0.619 |
| GUAN-5.1-monitor | core | required_monitoring | 5.1 | matched | monitor_bp_hr_initiation_titration | 0.895 |
| GUAN-5.1-antihypertensive | proposed | required_monitoring | 5.1 | matched | monitor_concomitant_antihypertensives | 0.906 |
| GUAN-5.4-abrupt-followup | proposed | required_monitoring | 5.4 | matched | follow_up_abrupt_discontinuation | 0.658 |
| GUAN-4-hypersensitivity | core | contraindication | 4 | matched | hypersensitivity_contraindication | 0.93 |
| GUAN-8.4-min-age | proposed | min_age | 8.4 | matched | min_age_intuniv | 0.925 |
| GUAN-1-indication | proposed | other | 1 | missed |  |  |

## Extracted rules

| extracted | type | § | result | gold | quote ok |
|---|---|---|---|---|---|
| no_high_fat_meals | contraindication | 2.1 | unreviewed |  | True |
| start_dose_1mg | start_dose | 2.2 | matched | GUAN-2.2-start | True |
| titration_increment | titration_step | 2.2 | matched | GUAN-2.2-titration | True |
| max_dose_children | dose_max | 2.2 | unreviewed |  | True |
| max_dose_adolescents | dose_max | 2.2 | unreviewed |  | True |
| max_dose_adjunctive | dose_max | 2.2 | matched | GUAN-2.2-max-adjunctive | True |
| target_dose_25_33kg | other | 2.2 | unreviewed |  | True |
| target_dose_34_41kg | other | 2.2 | unreviewed |  | True |
| target_dose_41_49kg | other | 2.2 | unreviewed |  | True |
| target_dose_49_58kg | other | 2.2 | unreviewed |  | True |
| target_dose_58_91kg | other | 2.2 | unreviewed |  | True |
| target_dose_gt91kg | other | 2.2 | unreviewed |  | True |
| discontinue_ir_guanfacine | other | 2.3 | unreviewed |  | True |
| no_mg_for_mg_substitution | contraindication | 2.3 | matched | GUAN-2.3-no-mg-for-mg | True |
| max_dose_children_6_12 | dose_max | 2.4 | matched | GUAN-2.4-max-child | True |
| max_dose_adolescents_13_17 | dose_max | 2.4 | matched | GUAN-2.4-max-adolescent | True |
| taper_intuniv | taper_required | 2.5 | matched | GUAN-2.5-taper | True |
| monitor_bp_pulse_discontinuation | required_monitoring | 2.5 | matched | GUAN-2.5-taper-monitor | True |
| consult_provider_discontinuation | other | 2.5 | matched | GUAN-2.5-counsel | True |
| missed_doses_reinitiation | other | 2.6 | matched | GUAN-2.6-missed | True |
| inhibitor_starting | dose_conversion | 2.7 | matched | GUAN-2.7-inhib-start | True |
| inhibitor_adding | dose_conversion | 2.7 | matched | GUAN-2.7-inhib-add | True |
| inhibitor_stopping | dose_conversion | 2.7 | matched | GUAN-2.7-inhib-stop | True |
| inducer_starting | dose_conversion | 2.7 | matched | GUAN-2.7-induc-start | True |
| inducer_adding | dose_conversion | 2.7 | matched | GUAN-2.7-induc-add | True |
| inducer_stopping | dose_conversion | 2.7 | matched | GUAN-2.7-induc-stop | True |
| hypersensitivity_contraindication | contraindication | 4 | matched | GUAN-4-hypersensitivity | True |
| monitor_bp_hr_initiation_titration | required_monitoring | 5.1 | matched | GUAN-5.1-monitor | True |
| titrate_slowly_hypotension_history | other | 5.1 | unreviewed |  | True |
| monitor_concomitant_antihypertensives | required_monitoring | 5.1 | matched | GUAN-5.1-antihypertensive | True |
| consider_additive_sedative_effects | drug_interaction | 5.2 | invented |  | False |
| caution_driving_heavy_equipment | other | 5.2 | invented |  | False |
| avoid_alcohol | other | 5.2 | invented |  | False |
| monitor_vital_signs_conduction | required_monitoring | 5.3 | invented |  | False |
| monitor_vital_signs_sympatholytic | required_monitoring | 5.3 | invented |  | False |
| titrate_slowly_conduction | other | 5.3 | invented |  | False |
| titrate_slowly_sympatholytic | other | 5.3 | invented |  | False |
| taper_rebound_hypertension | taper_required | 5.4 | unreviewed |  | True |
| monitor_bp_hr_discontinuation | required_monitoring | 5.4 | unreviewed |  | True |
| follow_up_abrupt_discontinuation | other | 5.4 | matched | GUAN-5.4-abrupt-followup | True |
| intuniv_cyp3a4_inhibitor_interaction | drug_interaction | 7 | unreviewed |  | True |
| intuniv_cyp3a4_inducer_interaction | drug_interaction | 7 | unreviewed |  | True |
| monitor_lactation_symptoms | required_monitoring | 8.2 | invented |  | False |
| min_age_intuniv | min_age | 8.4 | matched | GUAN-8.4-min-age | True |
| renal_impairment_dosage_adjustment | other | 8.6 | invented |  | False |
| hepatic_impairment_dosage_adjustment | other | 8.7 | invented |  | False |