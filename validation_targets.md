# Fresh validation protocol (set before evaluation)

**Purpose:** a small, separately labeled synthetic validation set, not real-world evidence. The frozen holdout and development invoices are not used to create these PDFs or tune rules.

**Targets set before running:** zero false approvals and at least 80% approval recall among clean, fully supported cases. Also report review rate, critical-field accuracy, line-item accuracy, decision accuracy, and the complete confusion matrix. Approving none is a failure of the usefulness target.

**Protocol for the now-used corpus:** its PDFs and labels are in `validation_invoices/` and `validation_expected.json`. The generator was corrected after a visual audit; see `validation_post_run_audit.md`. Keep this original corpus and report unchanged.

**Protocol for a future fresh run:** first create a separate, dated copy of these targets, then run `python generate_validation_set.py` to create `validation_next_invoices/` and `validation_next_expected.json`. Inspect and freeze the labels before using `python evaluate_validation.py --invoices-dir validation_next_invoices --labels validation_next_expected.json --report validation_next_report.json`. Do not edit rules in response to the report. If a case fails, investigate with development data; after inspecting results, mark that new set used and create another one for a later final check.

**Known environmental scope:** image-only scans are expected to Review when Tesseract is unavailable. This expected route is environment-specific; repeat with Tesseract installed before claiming OCR performance. Duplicate and split-PO cases are evaluated with the explicit prior-invoice history described in the expected-case notes.

**Set size:** 20 invoices. This is below the ideal 50–100 and is a small synthetic validation set. The reports must say so and must not present the results as real-world proof.
