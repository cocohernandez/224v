# Mock demo — guanfacine ER concordance (synthetic)

Left: what the chart shows. Right: what each checker concludes. Code = structured Rx columns; llm = reads notes (in the synthetic data, vitals/allergies/med lists exist only in notes).

**Key point:** structured Rx data shows 2 mg → 2 mg and passes. Only the notes reveal the ~5-week gap, so §2.6 (missed doses) is caught by the LLM checker and routed to a clinician, because a reason (shared decision making) is documented. The mother's self-taper is family-initiated, not a prescriber deviation.

### synthetic-1

| Patient timeline (left) | Rule (§) | Checker | Result (right) |
|---|---|---|---|
| **2022-05-16 (day 0)** clinic visit (index)<br>Rx: 1 mg<br>Start guanfacine ER 1 mg at bedtime. Cardiac history negative. Counseled not to stop suddenly. | Start at 1 mg/day, once daily. (§2.2) | code | ✅ concordant |
|  | Safety/efficacy not established under age 6. (§8.4) | code | ✅ concordant |
|  | Doses >4 mg/day not evaluated in ages 6-12. (§2.4) | code | ✅ concordant |
|  | Measure BP and HR before start, after increases, and periodically. (§5.1) | llm | ✅ concordant |
|  | Contraindicated with prior hypersensitivity to guanfacine products. (§4) | llm | ✅ concordant |
|  | Instruct patient/caregiver not to stop without consulting the provider. (§2.5) | llm | ✅ concordant |
|  | Maintenance target 0.05-0.12 mg/kg/day (1-7 mg/day total). (§2.2) | code | — n/a |
|  | Starting while on a CYP3A4 inhibitor: half the recommended dose. (§2.7) | llm | — n/a |
| **2022-06-13 (day 28)** clinic visit<br>Rx: 2 mg<br>Partial response, no missed doses. Increase to 2 mg. | Increase by no more than 1 mg per week. (§2.2) | code | ✅ concordant |
|  | Weight-band target ranges from Table 1. (§2.2) | code | ✅ concordant |
|  | Doses >4 mg/day not evaluated in ages 6-12. (§2.4) | code | ✅ concordant |
|  | After >=2 consecutive missed doses, consider re-titrating. (§2.6) | llm | — n/a |
|  | Measure BP and HR before start, after increases, and periodically. (§5.1) | llm | 🟡 needs clinician |
| **2022-09-03 (day 110)** telephone encounter<br>Rx: none<br>Mother self-tapered then stopped (dizziness, sleepiness at 2 mg). No Rx. Asked for BP/HR check in 2-3 days. | When stopping, taper by <=1 mg every 3-7 days. (§2.5) | llm | — n/a |
|  | Monitor BP and pulse when reducing or stopping. (§2.5) | llm | ✅ concordant |
|  | Instruct patient/caregiver not to stop without consulting the provider. (§2.5) | llm | ✅ concordant |
| **2022-10-06 (day 143)** clinic visit<br>Rx: 2 mg<br>Restart at 2 mg after ~5 weeks off; options incl. restarting at 1 mg discussed; shared decision making. | Increase by no more than 1 mg per week. (§2.2) | code | ✅ concordant |
|  | After >=2 consecutive missed doses, consider re-titrating. (§2.6) | llm | 🟡 needs clinician |
|  | Measure BP and HR before start, after increases, and periodically. (§5.1) | llm | ✅ concordant |
|  | Weight-band target ranges from Table 1. (§2.2) | code | ✅ concordant |

**Patient 1b** = Patient 1 with one planted prescriber error: 1 mg → 3 mg on day 7.

### synthetic-1b

| Patient timeline (left) | Rule (§) | Checker | Result (right) |
|---|---|---|---|
| **2022-05-16 (day 0)** clinic visit (index)<br>Rx: 1 mg<br>Start guanfacine ER 1 mg at bedtime. Cardiac history negative. Counseled not to stop suddenly. | Start at 1 mg/day, once daily. (§2.2) | code | ✅ concordant |
|  | Safety/efficacy not established under age 6. (§8.4) | code | ✅ concordant |
|  | Doses >4 mg/day not evaluated in ages 6-12. (§2.4) | code | ✅ concordant |
|  | Measure BP and HR before start, after increases, and periodically. (§5.1) | llm | ✅ concordant |
|  | Contraindicated with prior hypersensitivity to guanfacine products. (§4) | llm | ✅ concordant |
|  | Instruct patient/caregiver not to stop without consulting the provider. (§2.5) | llm | ✅ concordant |
|  | Maintenance target 0.05-0.12 mg/kg/day (1-7 mg/day total). (§2.2) | code | — n/a |
|  | Starting while on a CYP3A4 inhibitor: half the recommended dose. (§2.7) | llm | — n/a |
| **2022-05-23 (day 7)** clinic visit<br>Rx: 3 mg<br>PLANTED ERROR: increase 1 mg -> 3 mg one week after start. | Increase by no more than 1 mg per week. (§2.2) | code | 🚩 DEVIATION |
|  | Weight-band target ranges from Table 1. (§2.2) | code | ✅ concordant |
|  | Doses >4 mg/day not evaluated in ages 6-12. (§2.4) | code | ✅ concordant |
|  | After >=2 consecutive missed doses, consider re-titrating. (§2.6) | llm | — n/a |
|  | Measure BP and HR before start, after increases, and periodically. (§5.1) | llm | 🟡 needs clinician |
| **2022-09-03 (day 110)** telephone encounter<br>Rx: none<br>Mother self-tapered then stopped (dizziness, sleepiness at 2 mg). No Rx. Asked for BP/HR check in 2-3 days. | When stopping, taper by <=1 mg every 3-7 days. (§2.5) | llm | — n/a |
|  | Monitor BP and pulse when reducing or stopping. (§2.5) | llm | ✅ concordant |
|  | Instruct patient/caregiver not to stop without consulting the provider. (§2.5) | llm | ✅ concordant |
| **2022-10-06 (day 143)** clinic visit<br>Rx: 3 mg<br>Restart at 3 mg after ~5 weeks off (same documentation pattern as Patient 1). | Increase by no more than 1 mg per week. (§2.2) | code | ✅ concordant |
|  | After >=2 consecutive missed doses, consider re-titrating. (§2.6) | llm | 🟡 needs clinician |
|  | Measure BP and HR before start, after increases, and periodically. (§5.1) | llm | ✅ concordant |
|  | Weight-band target ranges from Table 1. (§2.2) | code | ✅ concordant |

_Not scored: the 05/16 cardiac-history screen (that's a methylphenidate rule, not a guanfacine label rule); the 2023-03-14 telehealth visit._