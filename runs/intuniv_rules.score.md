# Rule extraction score

- Recall, core gold (17): **8/17 = 47%**
- Recall, core + proposed (25): 9/25 = 36%
- v1 recall (original 10 compound rules, any part matched): 7/10 = 70%
- Precision, strict (matched to gold / all extracted): **9/9 = 100%**
- Precision, lenient (+ real label rules not in gold): 9/9 = 100%
- Quote-verification failures: **0** of 9

## Gold rules

| gold rule | tier | type | § | result | extracted | sim |
|---|---|---|---|---|---|---|
| GUAN-2.2-start | core | start_dose | 2.2 | matched | start_dose_1mg | 0.608 |
| GUAN-2.2-titration | core | titration_step | 2.2 | matched | titration_step_1mg | 0.733 |
| GUAN-2.2-target | core | dose_target_range | 2.2 | missed |  |  |
| GUAN-2.2-table1 | proposed | dose_target_range | 2.2 | missed |  |  |
| GUAN-2.4-max-child | core | dose_max | 2.4 | matched | max_dose_children | 0.796 |
| GUAN-2.4-max-adolescent | core | dose_max | 2.4 | matched | max_dose_adolescents | 0.8 |
| GUAN-2.2-max-adjunctive | core | dose_max | 2.2 | missed |  |  |
| GUAN-2.3-no-mg-for-mg | core | dose_conversion | 2.3 | missed |  |  |
| GUAN-2.3-switch-retitrate | core | dose_conversion | 2.3 | missed |  |  |
| GUAN-2.5-taper | core | taper_required | 2.5 | matched | taper_required_rebound | 0.687 |
| GUAN-2.5-taper-monitor | core | required_monitoring | 2.5 | missed |  |  |
| GUAN-2.5-counsel | proposed | counseling | 2.5 | missed |  |  |
| GUAN-2.6-missed | core | missed_dose | 2.6 | missed |  |  |
| GUAN-2.7-inhib-start | core | drug_interaction | 2.7 | missed |  |  |
| GUAN-2.7-inhib-add | core | drug_interaction | 2.7 | matched | interaction_cyp3a4_inhibitor | 0.653 |
| GUAN-2.7-inhib-stop | proposed | drug_interaction | 2.7 | missed |  |  |
| GUAN-2.7-induc-start | core | drug_interaction | 2.7 | matched | interaction_cyp3a4_inducer | 0.657 |
| GUAN-2.7-induc-add | core | drug_interaction | 2.7 | missed |  |  |
| GUAN-2.7-induc-stop | proposed | drug_interaction | 2.7 | missed |  |  |
| GUAN-5.1-monitor | core | required_monitoring | 5.1 | missed |  |  |
| GUAN-5.1-antihypertensive | proposed | required_monitoring | 5.1 | missed |  |  |
| GUAN-5.4-abrupt-followup | proposed | required_monitoring | 5.4 | missed |  |  |
| GUAN-4-hypersensitivity | core | contraindication | 4 | matched | contraindication_hypersensitivity | 0.78 |
| GUAN-8.4-min-age | proposed | min_age | 8.4 | matched | min_age_6 | 0.78 |
| GUAN-1-indication | proposed | other | 1 | missed |  |  |

## Extracted rules

| extracted | type | § | result | gold | quote ok |
|---|---|---|---|---|---|
| min_age_6 | min_age | Pediatric Use | matched | GUAN-8.4-min-age | True |
| start_dose_1mg | start_dose | Dosage and Administration | matched | GUAN-2.2-start | True |
| titration_step_1mg | titration_step | Dosage and Administration | matched | GUAN-2.2-titration | True |
| max_dose_children | dose_max | Dosage and Administration | matched | GUAN-2.4-max-child | True |
| max_dose_adolescents | dose_max | Dosage and Administration | matched | GUAN-2.4-max-adolescent | True |
| taper_required_rebound | taper_required | Dosage and Administration | matched | GUAN-2.5-taper | True |
| contraindication_hypersensitivity | contraindication | Contraindications | matched | GUAN-4-hypersensitivity | True |
| interaction_cyp3a4_inhibitor | drug_interaction | Dosage and Administration | matched | GUAN-2.7-inhib-add | True |
| interaction_cyp3a4_inducer | drug_interaction | Dosage and Administration | matched | GUAN-2.7-induc-start | True |