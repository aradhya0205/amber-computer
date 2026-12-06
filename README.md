# AMBER – AI Procurement Assistant

Evidence-backed supplier quotation evaluation for construction and data-center procurement
(Kaya AI hackathon – Track 03: Vertical Agents).

AMBER reads supplier quotations and technical specifications, levels the bids commercially, checks every
supplier against every requirement, and has a **Conductor** agent combine both into a recommendation.
Every number and verdict is linked to the source document and page. Nothing is sent or ordered without a human.

> **Honesty notes.** By default AMBER runs in **deterministic mode**: the agents are rule-based (no LLM),
> and the UI says so. With an Anthropic API key, Claude writes a plain-language summary of the computed
> result. Claude never decides statuses, totals or the outcome. The agents talk through an
> **MCP-compatible tool registry**, and the same tools are served by a stdio MCP server
> (`python -m amber.mcp_tools.server`). That server is a small hand-written JSON-RPC implementation, because the
> official `mcp` SDK's `cryptography` DLL is blocked by Windows Application Control on the development machine.

---

## 1. Features

| Area | What it does |
|---|---|
| **Projects** | Name, scope, required items and quantities, required on-site date, base currency, user-entered FX rates, tax and installation rules, manual requirements |
| **Documents** | Upload PDF, DOCX, XLSX/XLSM, CSV, TXT (multi-file, drag & drop, phone camera roll / files). Checks file type, size and magic bytes, and stores files under random names |
| **Document intelligence** | Text and tables with **page numbers** (sheet names for spreadsheets). Scanned pages use OCR when Tesseract is installed and are otherwise flagged **UNREADABLE**. A review screen shows what was extracted, with links to the source |
| **Bid Leveling Agent** | Supplier, quote number, dates, line items, quantities, unit prices, freight, tax, installation, discounts, warranty, payment terms, Incoterms, exclusions. Normalises number formats (`1.234,56`, `4,50,000`, `12.5k`), quantities (`four (4)`), dates (DMY/MDY, ambiguity flagged) and currencies. Handles **DDP/delivered terms without double counting**. **Missing costs are never zero**: an incomplete bid shows a known-cost floor and is never a confirmed winner. Totals and subtotals are reconciled |
| **Spec Compliance Agent** | Pulls requirements from spec tables or "shall" clauses (configurable terminology). Gives COMPLIANT / NON-COMPLIANT / UNKNOWN with document, page, snippet and reason. Handles units (kVA, kW, MW, BTU/h, TR, V/kV, A/kA, years→months, °F→°C), standards (UL 1778 = `UL1778` = `UL-1778` = `cULus … 1778`; negation and "pending" detected), conflicting values, synonyms (Li-ion = lithium-ion). Missing evidence → **UNKNOWN** |
| **Conductor** | Calls the agents through MCP tools, **re-verifies every evidence snippet on the cited page** (failures are downgraded to UNKNOWN), applies the decision rules, computes evidence-based confidence (capped at 95%) and lists unresolved issues |
| **Outcomes** | RECOMMENDED · PROVISIONAL – ADDITIONAL INFORMATION REQUIRED · BLOCKED – TECHNICAL NON-COMPLIANCE · MANUAL REVIEW REQUIRED · NO QUALIFIED SUPPLIER |
| **Communication** | Editable drafts: missing freight, missing costs, technical clarification, revised quotation, delivery confirmation, and an award recommendation for internal review (**only when the outcome is RECOMMENDED**). Never sent automatically |
| **Approval** | Human approve / reject / request information, written to the audit trail. Approving a non-RECOMMENDED outcome needs a written override justification. Approval is impossible when no supplier qualifies |
| **Reports** | Supplier comparison, technical compliance, commercial evaluation, final recommendation, evidence & audit, and a full report, each as **PDF and Excel** |
| **UI** | Dashboard, New Procurement, Supplier Comparison, AI Agent Results (evidence inspector), Reports, History, Settings. Mobile-first and responsive, installable **PWA** |

### Decision rules (enforced in `amber/agents/conductor.py`)
* A critical NON-COMPLIANT requirement → **BLOCKED**. A low price never overrides this.
* A critical UNKNOWN requirement → **MANUAL REVIEW REQUIRED**.
* A commercially incomplete bid (missing freight, tax, installation, item price or FX rate) → **PROVISIONAL**.
* RECOMMENDED only when the cheapest *qualified* bid is complete, no cheaper bid is still pending information,
  and there are no consistency problems. Human approval is still required.
* No qualifying supplier → **NO QUALIFIED SUPPLIER** (or BLOCKED for a single supplier).
* A requirement whose criticality cannot be determined is treated as **critical** (conservative default, with a warning).

---

## 2. Architecture

```
web/ (vanilla JS PWA, no build step)  ──HTTP/JSON──▶  amber/api/app.py (FastAPI)
                                                         │
                                         amber/agents/conductor.py  (Agent 3)
                                                         │  MCP-compatible tools/call
                                         amber/mcp_tools/registry.py ◀── also served over stdio by
                                         ┌───────────────┼───────────────┐      amber/mcp_tools/server.py
                       parse_quotation / extract_requirements   bid_leveling_evaluate   spec_compliance_evaluate
                       (amber/parsing/*)                         (Agent 1)               (Agent 2)
                                         amber/documents/extract.py (pypdfium2 + pypdf layout tables, DOCX, XLSX, CSV, OCR)
                                         amber/db.py (SQLite: projects, documents, runs, emails, approvals, audit)
                                         amber/reports/generate.py (reportlab PDF, openpyxl Excel)
                                         amber/agents/llm.py (optional Claude summary)
```

| Path | Purpose |
|---|---|
| `amber/config.py` | Environment / `.env` configuration |
| `amber/documents/extract.py`, `validation.py` | Extraction with page references; upload validation |
| `amber/parsing/normalize.py` | Money, quantity, date and unit normalisation |
| `amber/parsing/quote_parser.py` | Quotation extraction with evidence |
| `amber/parsing/spec_parser.py`, `terminology.json` | Requirement extraction; **configurable** synonyms, units and standards |
| `amber/parsing/evidence.py` | Evidence records + page verification |
| `amber/agents/bid_leveling.py` | Agent 1 |
| `amber/agents/spec_compliance.py` | Agent 2 |
| `amber/agents/conductor.py` | Agent 3 (orchestration, validation, decision) |
| `amber/agents/emails.py` | Email drafts |
| `amber/mcp_tools/registry.py`, `server.py` | MCP tool registry and stdio MCP server |
| `amber/api/app.py` | REST API + static frontend |
| `web/` | `index.html`, `app.js`, `styles.css`, `manifest.webmanifest`, `sw.js`, icons |
| `scripts/generate_sample_data.py` | Builds the **demo project** (fictional) |
| `scripts/generate_holdout.py`, `generate_holdout_v2.py`, `evaluate_holdout.py` | Holdout datasets and scorer |
| `tests/` | 126 automated tests |

---

## 3. Setup and run on Windows

Requirements: **Python 3.10+** (tested with 3.12). Open **PowerShell** in the project folder:

```powershell
cd D:\Project\amber-computer
```

```powershell
py -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```powershell
Copy-Item .env.example .env
```

```powershell
.\.venv\Scripts\python.exe scripts\generate_sample_data.py
```

```powershell
.\.venv\Scripts\python.exe run.py
```

Then open **http://localhost:8000** and click **Load demo project** on the dashboard.

Run the tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Run the holdout evaluations:

```powershell
.\.venv\Scripts\python.exe scripts\generate_holdout.py; .\.venv\Scripts\python.exe scripts\evaluate_holdout.py
```

```powershell
.\.venv\Scripts\python.exe scripts\generate_holdout_v2.py; .\.venv\Scripts\python.exe scripts\evaluate_holdout.py generated_v2
```

Run the stdio MCP server (for MCP clients):

```powershell
.\.venv\Scripts\python.exe -m amber.mcp_tools.server
```

Example MCP client configuration:
`{"command": "D:\\Project\\amber-computer\\.venv\\Scripts\\python.exe", "args": ["-m", "amber.mcp_tools.server"], "cwd": "D:\\Project\\amber-computer"}`

### Optional: Claude summaries
Edit `.env`: set `AMBER_LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY=...`, then restart. The model defaults to
`claude-opus-5-5` (`AMBER_LLM_MODEL`). Keys are only read from the environment, never entered in the UI.

### Optional: OCR for scanned PDFs
Install Tesseract (e.g. the UB-Mannheim Windows build) and add it to `PATH`. Settings shows "OCR: available".
Without it, scanned pages are flagged UNREADABLE and their content is never guessed.

---

## 4. Open AMBER on a phone

1. Keep `AMBER_HOST=0.0.0.0` (the default) and start `run.py`. It prints a **Phone:** address such as `http://192.168.1.23:8000`.
2. Connect the phone to the **same Wi-Fi** as the laptop and open that address in Safari or Chrome.
3. If Windows Firewall asks, allow Python on **Private** networks. If it didn't ask, run this once in an **administrator** PowerShell:

```powershell
New-NetFirewallRule -DisplayName "AMBER 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
```

4. Install as an app: on Android/Chrome use **⋮ → Add to Home screen**. On iPhone/Safari use **Share → Add to Home Screen**.
   (Offline app-shell caching through the service worker needs HTTPS or localhost. Over plain LAN HTTP the app still works and can still be added to the home screen.)

The phone layout uses a bottom tab bar, a slide-out menu, supplier **cards** instead of wide tables, 44 px touch targets,
16 px inputs (no iOS zoom) and horizontally scrolling tables. Verified with no page-level horizontal overflow at 375 px (phone), 768 px (tablet) and 1024 px+ (laptop).

---

## 5. Demo project (fictional demonstration data)

`scripts/generate_sample_data.py` creates **DEMO – Data Hall 2 UPS Procurement** (4 × 500 kVA UPS + lithium-ion battery cabinets):

| Supplier (fictional) | Format | Designed to show | AMBER result |
|---|---|---|---|
| Northwind Power Systems | PDF, USD, FCA | Complete & compliant | **QUALIFIED**, USD 1,000,255.00 |
| Bluegate Electrical Supply | XLSX, ambiguous date `12/11/2026` | **Missing freight** (EXW, none quoted) | **PROVISIONAL** – known floor USD 920,475 (cheaper, but incomplete) |
| Cobalt Critical Power | PDF, DDP, quotes 3 not 4 units | **Technical failure**: 450 kVA < 500 kVA. Lowest price | **BLOCKED** (quantity normalised to 4) |
| Delta Ridge Industrial | DOCX, EUR `158.000,00`, `four (4)` | **Incomplete evidence**: no UL 1778 (cites IEC only), runtime not stated | **MANUAL REVIEW** (EUR→USD at user-entered demo rate 1.08) |

**Outcome: PROVISIONAL – ADDITIONAL INFORMATION REQUIRED.** Northwind leads. Bluegate could be cheaper once freight is
priced, and Cobalt's lower price is explicitly rejected. AMBER drafts a freight request to Bluegate, a technical clarification
to Delta Ridge and a revised-quotation request to Cobalt. Reports download as PDF/Excel. The award-recommendation draft is
withheld because the evidence is not yet sufficient.

---

## 6. Test results

| Run | Result |
|---|---|
| Baseline (existing repo) | Folder was empty: **0 tests** |
| First full run of new suite | **113 passed, 8 failed**. Real bugs: award-email crash on RECOMMENDED, `380-480 V` parsed as −480 V, `"shall be X"` value capture, missing DDP sales-tax warning |
| After fixes (final) | **126 passed, 0 failed** |

Coverage: PDF/DOCX/XLSX/CSV extraction & page references, scanned-page detection, money/quantity/date/unit normalisation,
freight/tax/DDP, missing costs, currency, quantity normalisation, arithmetic & total reconciliation, UL 1778 and label
variants, negation/pending, kW-vs-kVA, conflicts, requirement extraction, evidence verification (wrong page/fabricated
snippet → downgraded), confidence scoring, Conductor orchestration via MCP tools, all decision rules, reports (PDF/XLSX),
email drafts, approval guard-rails, upload validation (type, spoofed magic bytes, size, binary CSV, path traversal),
stdio MCP server protocol, LLM labelling, and UI/mobile checks (viewport, PWA manifest/icons/service worker, responsive CSS,
touch targets, JS syntax). Mobile, tablet and desktop layouts were also checked by hand in a browser.

## 7. Holdout evaluation

| Set | Contents | Result |
|---|---|---|
| **Holdout v1 – initial run** (`holdout/RESULTS_initial.md`) | 3 unseen projects (CRAH cooling, switchgear, generators), 9 suppliers, CSV/TXT/PDF/DOCX/XLSX, BTU/h, kA, MW, scanned page | **124/158 (78.5%)**. Commercial extraction 100%. Failures: XLSX spec header variants ("Req", Parameter + Requirement columns, Y/N priority), "(Desirable)" vs "shall" |
| Holdout v1 – after general fixes (`holdout/RESULTS.md`) | same | 164/164. **Not an unbiased score**: fixes were made after seeing v1 |
| **Holdout v2 – fresh, run once, not tuned** (`holdout/RESULTS_generated_v2.md`) | 2 new projects (chillers in INR/TR/GST, busway with IP ratings), 5 suppliers | **73/86 (84.9%)**. Safety checks 100%, outcomes 2/2 acceptable, evidence 100% verified |

### Known failure cases (from holdout v2, deliberately left unfixed)
* A clause written only with a symbol (`Cooling capacity ≥ 500 TR [Mandatory]`) is not recognised as a requirement without "shall/minimum/…" wording.
* Parameters missing from `terminology.json` (e.g. "power supply") fall back to keyword matching and end up **UNKNOWN**.
* Values not in the synonym table (refrigerant R-134a vs R-1234ze) give **UNKNOWN** instead of NON-COMPLIANT.
* Ordinal ratings (IP55 meets IP54) are not compared, so the result is **UNKNOWN**.
* "Tax exempt" wording is treated as missing tax. A differently worded item ("Centrifugal chiller" vs required "Water-cooled chiller") is treated as not quoted.
* Each of these errs toward caution (UNKNOWN / incomplete / manual review). None produced a wrong recommendation.

## 8. Remaining limitations
* **No LLM is connected by default.** Extraction is rule-based and works best on typed documents with labelled fields or tables. Unusual layouts may need correcting on the review screen.
* **OCR** needs Tesseract (not installed on the dev machine, so the OCR code path is implemented but untested here). Scanned pages are flagged instead.
* PDF tables are rebuilt from layout text. Merged cells and multi-line cells can split rows.
* DOCX has no real page numbers: references follow explicit page breaks and are labelled *approximate*.
* Exchange rates are user-entered only, with no live feed.
* No authentication or multi-user roles: run it on a trusted network. Add a reverse proxy with TLS and auth before exposing it.
* The official `mcp` SDK (and `pdfplumber`/`pandas`) could not load on this machine because Windows Application Control blocks their unsigned DLLs. AMBER uses `pypdfium2`/`pypdf`, `openpyxl` and a hand-written MCP stdio server instead.
* Email is draft-only by design (no SMTP), and purchase orders are never issued.
