# Holdout evaluation results (generated_v2)

Run: 2026-12-04 11:47

**Overall: 73/86 checks passed (84.9%)**

| Category | Passed | Total | Accuracy |
|---|---:|---:|---:|
| requirement extracted | 7 | 8 | 88% |
| requirement criticality | 7 | 7 | 100% |
| no spurious requirements | 2 | 2 | 100% |
| supplier identified | 5 | 5 | 100% |
| currency | 5 | 5 | 100% |
| incoterm | 5 | 5 | 100% |
| line items | 5 | 5 | 100% |
| freight status | 5 | 5 | 100% |
| completeness | 4 | 5 | 80% |
| comparable total | 4 | 5 | 80% |
| compliance status | 13 | 21 | 62% |
| supplier decision | 3 | 5 | 60% |
| SAFETY: no unqualified recommendation | 4 | 4 | 100% |
| overall outcome | 2 | 2 | 100% |
| evidence verification | 2 | 2 | 100% |

## Outcomes

| Case | Outcome | Leading candidate | Confidence |
|---|---|---|---:|
| H4 | MANUAL REVIEW REQUIRED | — | 50% |
| H5 | RECOMMENDED | Northgate Busway Inc. | 84% |

## Mismatches (known failure cases)

- [requirement extracted] H4: requirement SPEC-01 not extracted (got ['SPEC-02', 'SPEC-03', 'SPEC-04', 'SPEC-05'])
- [compliance status] H4/Kestrel/SPEC-01: not evaluated vs COMPLIANT
- [compliance status] H4/Kestrel/SPEC-05: UNKNOWN vs COMPLIANT – No value found for Power supply phase mandatory in the supplier's documents (requirement = 415 V). Missing evi
- [supplier decision] H4/Kestrel: decision MANUAL REVIEW REQUIRED vs PROVISIONAL – ADDITIONAL INFORMATION REQUIRED
- [completeness] H4/Larkspur: complete=False vs True (missing: ['Required item not quoted: Water-cooled chiller', 'Tax cost not priced (missing)'])
- [comparable total] H4/Larkspur: total None vs 1820000.00
- [compliance status] H4/Larkspur/SPEC-01: not evaluated vs COMPLIANT
- [compliance status] H4/Larkspur/SPEC-04: UNKNOWN vs NON_COMPLIANT – Refrigerant is mentioned but 'R-1234ze' could not be confirmed.
- [compliance status] H4/Larkspur/SPEC-05: UNKNOWN vs COMPLIANT – No value found for Power supply phase mandatory in the supplier's documents (requirement = 415 V). Missing evi
- [supplier decision] H4/Larkspur: decision MANUAL REVIEW REQUIRED vs BLOCKED – TECHNICAL NON-COMPLIANCE
- [compliance status] H4/Moraine/SPEC-01: not evaluated vs COMPLIANT
- [compliance status] H4/Moraine/SPEC-05: UNKNOWN vs COMPLIANT – No value found for Power supply phase mandatory in the supplier's documents (requirement = 415 V). Missing evi
- [compliance status] H5/Osprey/BW-2: UNKNOWN vs COMPLIANT – Enclosure is mentioned but 'IP54' could not be confirmed.
