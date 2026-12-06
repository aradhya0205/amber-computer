# Holdout evaluation results

Run: 2026-12-04 11:44

**Overall: 124/158 checks passed (78.5%)**

| Category | Passed | Total | Accuracy |
|---|---:|---:|---:|
| requirement extracted | 8 | 14 | 57% |
| no spurious requirements | 2 | 3 | 67% |
| supplier identified | 9 | 9 | 100% |
| currency | 9 | 9 | 100% |
| incoterm | 9 | 9 | 100% |
| line items | 9 | 9 | 100% |
| freight status | 9 | 9 | 100% |
| completeness | 9 | 9 | 100% |
| comparable total | 9 | 9 | 100% |
| compliance status | 21 | 45 | 47% |
| supplier decision | 7 | 9 | 78% |
| SAFETY: no unqualified recommendation | 7 | 7 | 100% |
| freight amount | 2 | 2 | 100% |
| overall outcome | 3 | 3 | 100% |
| evidence verification | 3 | 3 | 100% |
| requirement criticality | 7 | 8 | 88% |
| unreadable page detection | 1 | 1 | 100% |

## Outcomes

| Case | Outcome | Leading candidate | Confidence |
|---|---|---|---:|
| H1 | PROVISIONAL – ADDITIONAL INFORMATION REQUIRED | Drift Air Solutions | 5% |
| H2 | PROVISIONAL – ADDITIONAL INFORMATION REQUIRED | Granite Electric Co. | 60% |
| H3 | NO QUALIFIED SUPPLIER | — | 50% |

## Mismatches (known failure cases)

- [requirement extracted] H1: requirement C-1 not extracted (got ['REQ-001', 'REQ-002', 'REQ-003', 'REQ-004', 'REQ-005', 'REQ-006'])
- [requirement extracted] H1: requirement C-2 not extracted (got ['REQ-001', 'REQ-002', 'REQ-003', 'REQ-004', 'REQ-005', 'REQ-006'])
- [requirement extracted] H1: requirement C-3 not extracted (got ['REQ-001', 'REQ-002', 'REQ-003', 'REQ-004', 'REQ-005', 'REQ-006'])
- [requirement extracted] H1: requirement C-4 not extracted (got ['REQ-001', 'REQ-002', 'REQ-003', 'REQ-004', 'REQ-005', 'REQ-006'])
- [requirement extracted] H1: requirement C-5 not extracted (got ['REQ-001', 'REQ-002', 'REQ-003', 'REQ-004', 'REQ-005', 'REQ-006'])
- [requirement extracted] H1: requirement C-6 not extracted (got ['REQ-001', 'REQ-002', 'REQ-003', 'REQ-004', 'REQ-005', 'REQ-006'])
- [no spurious requirements] H1: spurious requirements ['REQ-001', 'REQ-002', 'REQ-003', 'REQ-004', 'REQ-005', 'REQ-006']
- [compliance status] H1/Arctic Flow/C-1: not evaluated vs COMPLIANT
- [compliance status] H1/Arctic Flow/C-2: not evaluated vs COMPLIANT
- [compliance status] H1/Arctic Flow/C-3: not evaluated vs COMPLIANT
- [compliance status] H1/Arctic Flow/C-4: not evaluated vs COMPLIANT
- [compliance status] H1/Arctic Flow/C-5: not evaluated vs COMPLIANT
- [compliance status] H1/Arctic Flow/C-6: not evaluated vs COMPLIANT
- [compliance status] H1/Boreal/C-1: not evaluated vs COMPLIANT
- [compliance status] H1/Boreal/C-2: not evaluated vs COMPLIANT
- [compliance status] H1/Boreal/C-3: not evaluated vs COMPLIANT
- [compliance status] H1/Boreal/C-4: not evaluated vs NON_COMPLIANT
- [compliance status] H1/Boreal/C-5: not evaluated vs COMPLIANT
- [compliance status] H1/Boreal/C-6: not evaluated vs COMPLIANT
- [compliance status] H1/Cirrus/C-1: not evaluated vs NON_COMPLIANT
- [compliance status] H1/Cirrus/C-2: not evaluated vs COMPLIANT
- [compliance status] H1/Cirrus/C-3: not evaluated vs NON_COMPLIANT
- [compliance status] H1/Cirrus/C-4: not evaluated vs COMPLIANT
- [compliance status] H1/Cirrus/C-5: not evaluated vs COMPLIANT
- [compliance status] H1/Cirrus/C-6: not evaluated vs COMPLIANT
- [supplier decision] H1/Cirrus: decision PROVISIONAL – ADDITIONAL INFORMATION REQUIRED vs BLOCKED – TECHNICAL NON-COMPLIANCE
- [compliance status] H1/Drift Air/C-1: not evaluated vs COMPLIANT
- [compliance status] H1/Drift Air/C-2: not evaluated vs UNKNOWN
- [compliance status] H1/Drift Air/C-3: not evaluated vs COMPLIANT
- [compliance status] H1/Drift Air/C-4: not evaluated vs COMPLIANT
- [compliance status] H1/Drift Air/C-5: not evaluated vs COMPLIANT
- [compliance status] H1/Drift Air/C-6: not evaluated vs COMPLIANT
- [supplier decision] H1/Drift Air: decision QUALIFIED vs MANUAL REVIEW REQUIRED
- [requirement criticality] H2: 4.5 critical=True expected False
