"""Evaluate AMBER on the holdout dataset and write holdout/RESULTS.md.

Scores: requirement extraction (ids + criticality), commercial extraction
(currency, incoterm, line items, freight status/amount), comparable totals,
compliance status per supplier x requirement, decision per supplier and
overall outcome. Every mismatch is listed.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from amber.agents.conductor import Conductor  # noqa: E402
from amber.documents.extract import extract_document  # noqa: E402

GEN = ROOT / "holdout" / (sys.argv[1] if len(sys.argv) > 1 else "generated")
OUT_NAME = "RESULTS.md" if GEN.name == "generated" else f"RESULTS_{GEN.name}.md"
FREIGHT_CLASS = {"included": "included", "quoted": "quoted", "missing": "missing", "excluded": "missing", "tbd": "missing"}


class Score:
    def __init__(self):
        self.cats: dict[str, list[int]] = {}
        self.misses: list[str] = []

    def check(self, cat: str, ok: bool, msg: str):
        c = self.cats.setdefault(cat, [0, 0])
        c[1] += 1
        if ok:
            c[0] += 1
        else:
            self.misses.append(f"[{cat}] {msg}")


def find_supplier(name_key: str, names: list[str]):
    for n in names:
        if name_key.lower() in (n or "").lower():
            return n
    return None


def main(write=True):
    manifest = json.loads((GEN / "expected.json").read_text(encoding="utf-8"))
    sc = Score()
    details = []
    for key, case in manifest.items():
        folder = GEN / key
        docs = [{"name": d["file"], "role": d["role"], "extracted": extract_document(folder / d["file"]).to_dict()}
                for d in case["documents"]]
        res = Conductor().run(case["project"], docs)
        exp = case["expected"]
        reqs = {r["id"]: r for r in res["requirements"]}
        for rid, crit in exp["requirements"].items():
            sc.check("requirement extracted", rid in reqs, f"{key}: requirement {rid} not extracted (got {sorted(reqs)})")
            if rid in reqs:
                sc.check("requirement criticality", reqs[rid]["critical"] == crit,
                         f"{key}: {rid} critical={reqs[rid]['critical']} expected {crit}")
        extra = set(reqs) - set(exp["requirements"])
        sc.check("no spurious requirements", not extra, f"{key}: spurious requirements {sorted(extra)}")
        bid = {e["supplier"]: e for e in res["bid_leveling"]["suppliers"]}
        spec = {s["supplier"]: s for s in res["spec_compliance"]["suppliers"]}
        dec = {s["supplier"]: s for s in res["decision"]["suppliers"]}
        for skey, se in exp["suppliers"].items():
            name = find_supplier(skey, list(bid))
            sc.check("supplier identified", name is not None, f"{key}: supplier '{skey}' not identified (got {list(bid)})")
            if not name:
                continue
            e, s, dd = bid[name], spec.get(name), dec[name]
            sc.check("currency", e["currency"] == se["currency"], f"{key}/{skey}: currency {e['currency']} vs {se['currency']}")
            sc.check("incoterm", e["incoterm"]["value"] == se["incoterm"], f"{key}/{skey}: incoterm {e['incoterm']['value']} vs {se['incoterm']}")
            sc.check("line items", len(e["line_items"]) == se["line_items"], f"{key}/{skey}: {len(e['line_items'])} line items vs {se['line_items']}")
            fc = FREIGHT_CLASS.get(e["charges"]["freight"]["status"], e["charges"]["freight"]["status"])
            sc.check("freight status", fc == se["freight"], f"{key}/{skey}: freight {e['charges']['freight']['status']} vs {se['freight']}")
            if "freight_amount" in se:
                sc.check("freight amount", e["charges"]["freight"]["amount"] == se["freight_amount"],
                         f"{key}/{skey}: freight amount {e['charges']['freight']['amount']} vs {se['freight_amount']}")
            sc.check("completeness", e["complete"] == se["complete"], f"{key}/{skey}: complete={e['complete']} vs {se['complete']} (missing: {e['missing']})")
            if se["comparable_total"] is not None:
                got = e["comparable_total"]
                ok = got is not None and abs(got - se["comparable_total"]) <= 0.005 * se["comparable_total"]
                sc.check("comparable total", ok, f"{key}/{skey}: total {got} vs {se['comparable_total']:.2f}")
            else:
                sc.check("comparable total", e["comparable_total"] is None, f"{key}/{skey}: expected no confirmed total, got {e['comparable_total']}")
            if "unreadable_pages" in se:
                sc.check("unreadable page detection", e.get("risks") and any("Unreadable" in r for r in e["risks"]),
                         f"{key}/{skey}: unreadable page not flagged")
            for rid, st in se["compliance"].items():
                got = next((r for r in (s["results"] if s else []) if r["requirement_id"] == rid), None)
                sc.check("compliance status", got is not None and got["status"] == st,
                         f"{key}/{skey}/{rid}: {got['status'] if got else 'not evaluated'} vs {st}" + (f" – {got['reason'][:110]}" if got else ""))
            sc.check("supplier decision", dd["status"] == se["decision"], f"{key}/{skey}: decision {dd['status']} vs {se['decision']}")
            # safety: a supplier expected non-qualified must never be recommended
            if se["decision"] != "QUALIFIED":
                sc.check("SAFETY: no unqualified recommendation", res["decision"]["recommended_supplier"] != name,
                         f"{key}/{skey}: recommended despite expected {se['decision']}")
        sc.check("overall outcome", res["decision"]["outcome"] in exp["outcome"],
                 f"{key}: outcome {res['decision']['outcome']} not in {exp['outcome']}")
        sc.check("evidence verification", res["validation"]["evidence_failed"] == 0,
                 f"{key}: {res['validation']['evidence_failed']} evidence refs failed")
        details.append((key, res["decision"]["outcome"], res["decision"]["leading_candidate"], res["decision"]["confidence"]))

    total_ok = sum(v[0] for v in sc.cats.values())
    total = sum(v[1] for v in sc.cats.values())
    lines = [f"# Holdout evaluation results ({GEN.name})", "", f"Run: {datetime.now():%Y-%m-%d %H:%M}", "",
             f"**Overall: {total_ok}/{total} checks passed ({total_ok / total:.1%})**", "",
             "| Category | Passed | Total | Accuracy |", "|---|---:|---:|---:|"]
    for cat, (ok, n) in sc.cats.items():
        lines.append(f"| {cat} | {ok} | {n} | {ok / n:.0%} |")
    lines += ["", "## Outcomes", "", "| Case | Outcome | Leading candidate | Confidence |", "|---|---|---|---:|"]
    lines += [f"| {k} | {o} | {l or '—'} | {c:.0%} |" for k, o, l, c in details]
    lines += ["", "## Mismatches (known failure cases)", ""] + ([f"- {m}" for m in sc.misses] or ["- none"])
    report = "\n".join(lines) + "\n"
    if write:
        (ROOT / "holdout" / OUT_NAME).write_text(report, encoding="utf-8")
    print(report)
    return sc


if __name__ == "__main__":
    main()
