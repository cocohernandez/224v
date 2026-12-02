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
| GUAN-2.2-start | core | start_dose | 2.2 | matched | GUAN-2.2-start |  |
| GUAN-2.2-titration | core | titration_step | 2.2 | matched | GUAN-2.2-titrate |  |
| GUAN-2.2-target | core | dose_target_range | 2.2 | matched | GUAN-2.4-target-child |  |
| GUAN-2.4-max-child | core | dose_max | 2.4 | matched | GUAN-2.4-max-child |  |
| GUAN-2.4-max-adolescent | core | dose_max | 2.4 | matched | GUAN-2.4-max-adolescent |  |
| GUAN-2.2-max-adjunctive | core | dose_max | 2.2 | missed |  |  |
| GUAN-2.3-no-mg-for-mg | core | dose_conversion | 2.3 | matched | GUAN-2.3-no-mg-substitution |  |
| GUAN-2.3-switch-retitrate | core | dose_conversion | 2.3 | matched | GUAN-2.3-discontinue-IR |  |
| GUAN-2.5-taper | core | taper_required | 2.5 | matched | GUAN-2.5-taper |  |
| GUAN-2.5-taper-monitor | core | required_monitoring | 2.5 | matched | GUAN-2.5-monitoring |  |
| GUAN-2.6-missed | core | missed_dose | 2.6 | matched | GUAN-2.6-missed-dose-reinitiation |  |
| GUAN-2.7-inhib-start | core | drug_interaction | 2.7 | matched | GUAN-2.7-inhibitor-start |  |
| GUAN-2.7-inhib-add | core | drug_interaction | 2.7 | matched | GUAN-2.7-inhibitor-add |  |
| GUAN-2.7-induc-start | core | drug_interaction | 2.7 | matched | GUAN-2.7-inducer-start |  |
| GUAN-2.7-induc-add | core | drug_interaction | 2.7 | matched | GUAN-2.7-inducer-add |  |
| GUAN-5.1-monitor | core | required_monitoring | 5.1 | matched | GUAN-5.1-monitor-1 |  |
| GUAN-4-hypersensitivity | core | contraindication | 4 | matched | GUAN-4-hypersensitivity |  |

## Extracted rules

| extracted | type | § | result | gold | quote ok |
|---|---|---|---|---|---|
| GUAN-1-indication-monotherapy | indication | 1 | valid_not_in_gold |  | True |
| GUAN-1-indication-adjunctive | indication | 1 | valid_not_in_gold |  | True |
| GUAN-2.1-swallow | administration | 2.1 | valid_not_in_gold |  | True |
| GUAN-2.1-crush | administration | 2.1 | valid_not_in_gold |  | True |
| GUAN-2.1-food | administration | 2.1 | valid_not_in_gold |  | True |
| GUAN-2.2-admin | administration | 2.2 | valid_not_in_gold |  | True |
| GUAN-2.2-start | start_dose | 2.2 | matched | GUAN-2.2-start | True |
| GUAN-2.2-titrate | titration_step | 2.2 | matched | GUAN-2.2-titration | True |
| GUAN-2.2-weight-table | dose_target_range | 2.2 | valid_not_in_gold |  | True |
| GUAN-2.3-discontinue-IR | dose_conversion | 2.3 | matched | GUAN-2.3-switch-retitrate | True |
| GUAN-2.3-no-mg-substitution | dose_conversion | 2.3 | matched | GUAN-2.3-no-mg-for-mg | True |
| GUAN-2.4-target-child | dose_target_range | 2.4 | matched | GUAN-2.2-target | True |
| GUAN-2.4-target-adolescent | dose_target_range | 2.4 | valid_not_in_gold |  | True |
| GUAN-2.4-max-child | dose_max | 2.4 | matched | GUAN-2.4-max-child | True |
| GUAN-2.4-max-adolescent | dose_max | 2.4 | matched | GUAN-2.4-max-adolescent | True |
| GUAN-2.5-counseling | counseling | 2.5 | valid_not_in_gold |  | True |
| GUAN-2.5-monitoring | required_monitoring | 2.5 | matched | GUAN-2.5-taper-monitor | True |
| GUAN-2.5-taper | taper_required | 2.5 | matched | GUAN-2.5-taper | True |
| GUAN-2.6-missed-dose-reinitiation | missed_dose | 2.6 | matched | GUAN-2.6-missed | True |
| GUAN-2.7-inhibitor-start | drug_interaction | 2.7 | matched | GUAN-2.7-inhib-start | True |
| GUAN-2.7-inhibitor-add | drug_interaction | 2.7 | matched | GUAN-2.7-inhib-add | True |
| GUAN-2.7-inhibitor-stop | drug_interaction | 2.7 | valid_not_in_gold |  | True |
| GUAN-2.7-inducer-start | drug_interaction | 2.7 | matched | GUAN-2.7-induc-start | True |
| GUAN-2.7-inducer-add | drug_interaction | 2.7 | matched | GUAN-2.7-induc-add | True |
| GUAN-2.7-inducer-stop | drug_interaction | 2.7 | valid_not_in_gold |  | True |
| GUAN-3-forms | other | 3 | valid_not_in_gold |  | True |
| GUAN-4-hypersensitivity | contraindication | 4 | matched | GUAN-4-hypersensitivity | True |
| GUAN-5.1-monitor-1 | required_monitoring | 5.1 | matched | GUAN-5.1-monitor | True |
| GUAN-5.1-caution-1 | caution_population | 5.1 | valid_not_in_gold |  | True |
| GUAN-5.1-counseling-1 | counseling | 5.1 | valid_not_in_gold |  | True |
| GUAN-5.1-monitor-2 | required_monitoring | 5.1 | valid_not_in_gold |  | True |
| GUAN-5.2-additive-sedation | drug_interaction | 5.2 | valid_not_in_gold |  | True |
| GUAN-5.2-counseling-driving | counseling | 5.2 | valid_not_in_gold |  | True |
| GUAN-5.2-counseling-alcohol | counseling | 5.2 | valid_not_in_gold |  | True |
| GUAN-5.3-titrate-slowly | caution_population | 5.3 | valid_not_in_gold |  | True |
| GUAN-5.3-monitor-vitals | required_monitoring | 5.3 | valid_not_in_gold |  | True |
| GUAN-5.4-taper | taper_required | 5.4 | valid_not_in_gold |  | True |
| GUAN-5.4-monitor | required_monitoring | 5.4 | valid_not_in_gold |  | True |
| GUAN-7-CYP3A4-inhibitor | drug_interaction | 7 | valid_not_in_gold |  | True |
| GUAN-7-CYP3A4-inducer | drug_interaction | 7 | valid_not_in_gold |  | True |
| GUAN-8.1-registry | counseling | 8.1 | valid_not_in_gold |  | True |
| GUAN-8.2-monitor-infant | required_monitoring | 8.2 | valid_not_in_gold |  | True |
| GUAN-8.4-min-age | min_age | 8.4 | valid_not_in_gold |  | True |
| GUAN-8.5-geriatric-not-established | caution_population | 8.5 | valid_not_in_gold |  | True |
| GUAN-8.6-renal-reduction | organ_impairment_adjustment | 8.6 | valid_not_in_gold |  | True |
| GUAN-8.7-hepatic-reduction | organ_impairment_adjustment | 8.7 | valid_not_in_gold |  | True |