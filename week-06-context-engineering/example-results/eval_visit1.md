# Eval: visit1, results in results/

| strategy | fields right | accuracy | wrong | caught by checks | input tokens (all patients) | largest window | model calls |
|---|---|---|---|---|---|---|---|
| full | 91/96 | 94.8% | 5 | 5 | 320,461 | 168,648 | 12 |
| filtered | 95/96 | 99.0% | 1 | 1 | 8,742 | 614 | 12 |
| jit | 95/96 | 99.0% | 1 | 1 | 30,833 | 728 | 48 |
| subagents | 94/96 | 97.9% | 2 | 2 | 74,042 | 18,306 | 36 |

## Wrong fields

- full p02: wrong active_meds; caught active_meds; flags med_not_current
- full p04: wrong allergies; caught allergies; flags allergy_not_current
- full p05: wrong allergies; caught allergies; flags allergy_missing
- full p06: wrong active_meds; caught active_meds; flags med_missing
- full p07: wrong allergies; caught allergies; flags allergy_missing
- filtered p07: wrong allergies; caught allergies; flags allergy_missing
- jit p07: wrong allergies; caught allergies; flags allergy_missing
- subagents p02: wrong active_meds; caught active_meds; flags med_not_current
- subagents p04: wrong allergies; caught allergies; flags allergy_not_current
