# AP Copilot: build and demo guide

This guide explains the current project, how to run it, and a sensible order for extending it. The app is a case-study prototype for **PS-1: Finance / AP, invoice processing from PDF to decision**.

## 1. Run the project

Open PowerShell in the project directory:

```powershell
cd "C:\Users\RAUNAK KUMAR GIRI\Documents\ChatGPT\zamp"
python -m pip install -r requirements.txt
python generate_scenarios.py
python generate_diverse_development.py
python generate_development_expansion.py
python generate_supplier_development.py
python validate_fixtures.py
python make_sample_pdfs.py
python make_scanned_samples.py
python -m streamlit run app.py
```

Open the local URL printed by Streamlit, usually `http://localhost:8501`. Use **Improved local / OCR** without an API key. To enable Gemini, set `$env:GEMINI_API_KEY="your-key"` in PowerShell. **Gemini PDF vision** always sends the selected PDF to Google; **Hybrid** sends it only when local extraction leaves critical fields missing or weak. Gemini extracts candidate fields and quotes; evidence checks and local rules still govern the recommendation. Results are cached by file hash, mode, and model. The default model can be changed with `GEMINI_MODEL`. For this demo, send synthetic invoices only; Google's free tier may use submitted content to improve its products.

Local OCR requires the Tesseract application to be installed separately; `pytesseract` is only its Python wrapper. Without it, scanned PDFs are routed to Review unless Gemini vision can read and provide evidence for them. The scan fixture demonstrates OCR and Gemini paths.

## 2. Follow the app workflow

1. Choose one of 80 prepared development cases or upload a PDF.
2. The app validates the file and reads its text.
3. The local parser, Tesseract OCR, Gemini vision, or Hybrid path fills candidate fields. Evidence checks look for source quotes and adjust a heuristic support score. If a quote is absent, unsupported, or cannot be checked, the result routes to Review. Scores are not calibrated probabilities.
4. The rules match the invoice PO and supplier, compare every item code, unit price, ordered quantity, and per-line receiving requirement against `data/po_lines.csv`, then reconcile line extensions and invoice totals. They subtract prior non-rejected invoices from PO amount and line quantities. A nonzero opening PO balance without source-backed line-quantity allocations forces Review; the header dollars alone cannot prove which SKUs remain.
5. The result appears as **Approve**, **Review**, or **Reject** with each rule and its evidence.
6. The PDF, extracted fields, rules, and result are saved to `ap_copilot.db`.
7. A reviewer can correct a scalar field with an exact source quote; the app validates it, reruns the rules, and records the old/new value and recommendation. A separate approve/reject action still requires a comment. Vendor email text is a draft only.
8. The Evaluation tab compares all 80 prepared examples with `expected.json`, calculates field and decision accuracy plus a confusion matrix, and stores the last-tested result without adding sample runs to the live invoice history.

Uploading the exact same PDF twice with the same extraction method returns the original run, using a SHA-256 file hash. The same file can be reprocessed using a different extractor. A different PDF with the same vendor and invoice number creates a new run and is flagged by the invoice-level duplicate rule.

## 3. Know where to make changes

| File | Responsibility |
|---|---|
| `app.py` | Streamlit screens, stage timings, PDF evidence preview, history, risk-ranked review queue, scorecard, editable policy/master data |
| `extract.py` | PDF text extraction, local OCR, pattern parsing, Gemini PDF extraction, schema validation, source-evidence and confidence checks |
| `pdf_evidence.py` | Highlight evidence snippets on a review-only PDF preview copy |
| `models.py` | Validated invoice fields, line-item schema, and rule-result shape |
| `rules.py` | Vendor, bank, duplicate, PO header and balance, PO line/receipt matching, date, currency, line-item math, total math, final decision |
| `config/policy.json` | Required fields, currency, size limit, tolerances |
| `pipeline.py` | End-to-end orchestration and file idempotency |
| `database.py` | SQLite storage for runs, cached extractions, review actions, corrections, evaluations, and failures |
| `evaluation.py` | Runs the labeled 80-case development set against truth data and computes field/decision accuracy |
| `generate_diverse_development.py` | Adds 10 development cases for label order, alternate layouts, comma decimals, multi-page PDFs, and policy exceptions |
| `generate_development_expansion.py` | Adds 25 development cases with extraction, bank, vendor, currency, quantity, receiving, and policy variations |
| `generate_supplier_development.py` | Adds 20 detailed invoices across Harborlight, Metro Paper, Redwood, and Blue Oak |
| `tests/test_regression.py` | Focused checks for PO matching, cumulative consumption, missing fields, unreadable scans, and untrusted document instructions |
| `generate_holdout.py` | Generates 6 broad-layout synthetic holdout invoices |
| `generate_reference_invoices.py` | Generates 19 original invoices covering scenario types from the provided references |
| `evaluate_holdout.py` | Measures holdout field/decision accuracy, false approvals, and layout-level results |
| `holdout_expected.json` | Ground-truth labels for the 6 broad-layout holdout cases; keep isolated from development fixtures |
| `reference_expected.json` | Ground-truth labels for the 19 additional reference-inspired scenarios |
| `holdout_invoices/*.pdf` | Synthetic holdout invoice PDFs, separate from development samples |
| `reference_invoices/*.pdf` | New fictional PDFs based on reference scenario categories, not copied content |
| `holdout_report.json` | Latest local holdout baseline report |
| `health_app.py` | Standalone FastAPI `/health` endpoint |
| `render.yaml` | Render deployment blueprint with a persistent SQLite disk |
| `data/vendors.csv` | Fictional vendor master with onboarding, tax, bank-verification, remittance, service, risk, and ownership details |
| `data/pos.csv` | Fictional PO headers with approval, budget, contract, delivery, receipt, and balance details |
| `data/po_lines.csv` | PO item schedules used for invoice code, quantity, unit-price, and receiving checks |
| `sample_invoices/*.txt` | Detailed fictional invoice source records used to generate the samples |
| `sample_invoices/*.pdf` | 80 searchable or raster-only development PDFs; includes five scans with warm/cool color, monochrome, blur, and photo effects |
| `expected.json` | Ground truth for evaluation |
| `assumptions.md` | Policy assumptions to explain during the interview |
| `validate_fixtures.py` | Pre-PDF fact and expected-route consistency check for all development fixtures |
| `holdout_adjudication_draft.json` | Proposed policy review of the original expected-Approve holdout labels; pending independent human sign-off and not used for scoring |
| `holdout_label_audit.md` | Case-by-case explanation of the proposed holdout label changes |

## 4. Add a new invoice scenario

1. Copy one of the detailed text fixtures in `sample_invoices` and give it a descriptive filename.
2. Use supported labels such as `Vendor:`, `Vendor Address:`, `Vendor Tax ID:`, `Invoice Number:`, `Invoice Date:`, `Due Date:`, `Payment Terms:`, `PO Number:`, `Currency:`, `Bill To:`, `Ship To:`, `Subtotal:`, `Tax:`, `Shipping:`, `Other Charges:`, `Total:`, and `Bank Account Ending:`.
3. Add item rows in this fixture format: `Line Item: SKU | description | quantity | unit price | extension amount`.
4. Run `python validate_fixtures.py`, then `python make_sample_pdfs.py` to create styled PDFs; the PDF generator invokes the checker again and stops on any mismatch. Run `python make_scanned_samples.py` to create the raster-only photo scan.
5. Add a row to `expected.json` with the PDF filename, expected decision, short reason, and known expected fields.
6. Run the Evaluation tab and inspect both decision and field-level mismatches.
7. If the scenario is valid, update the relevant vendor or PO fixture and document the policy assumption.

Evaluation cases are isolated from one another so repeated fictional totals do not accidentally influence unrelated scenarios. The possible-duplicate and exact-duplicate cases receive only the happy-path invoice as their explicit history seed; keep them after `happy_path.pdf` in `expected.json` so this setup stays clear. The opening amount on PO-1002 has no SKU-level historical allocation, so its split service fixture is expected to Review until that master-data gap is resolved.

## 5. How the recommendation is determined

The rules return individual outcomes with evidence. The final result uses this priority:

1. Any explicit `reject` rule makes the recommendation **Reject**.
2. Otherwise, any `review` rule makes it **Review**.
3. Only when every applicable rule passes does the app recommend **Approve**.

No invoice text can change policy. The prompt-injection sample is deliberately treated as ordinary untrusted document text.

## 6. Demo and deployment path

1. Process `happy_path.pdf` and narrate field extraction, PO balance, PO line/receipt comparisons, line math, and source highlights.
2. Process `prompt_injection.pdf` and state that invoice text is untrusted input. This development fixture is otherwise PO-matched and should retain the clean invoice result despite its embedded instruction.
3. Process `urgent_bank_change.pdf` or `bank_mismatch.pdf` and show the risk-ranked review flow.
4. Process `exact_duplicate.pdf` after the happy path; then show `possible_duplicate.pdf` as a review signal rather than a fraud conclusion.
5. Show the scan case using Gemini if a key is configured; otherwise explain the safe OCR-unavailable review route.
6. Run the evaluation, then show actual measured results, the confusion matrix, and any failures.
7. Close with the dashboard, reviewer correction metric, policy assumptions, and limitations.

Run `python validate_fixtures.py` and the focused regression checks with `python -m unittest discover -s tests -v`. Run development Evaluation separately from the frozen baseline; do not tune against the holdout. `holdout_adjudication_draft.json` is pending independent human sign-off and must not be used for scoring yet. The original baseline report in `holdout_report.json` was not rerun after parser or policy changes. Current limitations are summarized in README.md. Start the standalone health endpoint in a second terminal with `python -m uvicorn health_app:app --port 8000`, then open `http://localhost:8000/health`. The Render blueprint configures the Streamlit service's health path and mounts SQLite storage. Before submitting, confirm the deployed URL and Run Evaluation action work.

## 7. Interview answers to prepare

- **Why rules over LLM decisions?** Rule outcomes are deterministic, auditable, and consistent. The model supplies extracted facts and confidence only.
- **What if the total is misread?** Field confidence, item-extension math, subtotal-to-total math, PO balance, and human review can catch it. No single extracted number approves payment alone.
- **What changes at 500 invoices/day?** Queue and batch ingestion, durable Postgres/object storage, concurrency controls, idempotent workers, OCR/model service budgets, monitoring, and human review capacity.
- **How handle credit notes and currency conversion?** Credit notes require explicit signed allocation rules and foreign currency requires approved FX rates. PO line and receipt matching now runs with evidence, but production still needs authoritative ERP-sourced receipts.
- **False approve vs false reject?** A false approval risks money and fraud; a false reject costs review time. The current rule policy intentionally routes uncertainty to Review.

## 8. Safe next development steps

Build these in order so each layer has a working foundation:

1. Fix the holdout over-review problem using a new labeled validation set, then inspect false approvals separately; do not tune against the frozen 25-case set.
2. Add authenticated reviewer identity and SSO.
3. Connect authoritative ERP PO, receipt, invoice, and status data with idempotency and concurrency-safe reservations.
4. Expand real-layout and locale coverage based on reviewed errors.
5. Replace SQLite with a managed durable database for multi-user use.

## 9. Current limitations

- Pattern extraction expects the explicit field labels used in the samples and ISO dates. Line-item rows use the fixture format above; other vendor table layouts need new parsing rules.
- Local patterns do not understand arbitrary layouts. Raster-only scans need a working Tesseract binary or an enabled Gemini mode.
- PO header `amount_invoiced` is treated as the starting ledger snapshot; prior non-rejected app runs are added on top. Production must avoid double-counting by sourcing a single authoritative ERP balance and reconciling invoice identities.
- Prior invoices in Review conservatively reserve PO value and quantities; rejected invoices do not. This demo has no concurrency control for simultaneous submissions.
- The sample set is deliberately small and fictional; its score is not a real-world accuracy claim.
- The 2% tolerance and duplicate policy are demonstration assumptions, not universal accounting controls.
- SQLite stores the invoice PDF and extracted text locally. Do not use real sensitive invoices in this demo.
- Review actions are recorded but are not a payment approval or ERP transaction. Follow-up emails are drafts and are never sent.
