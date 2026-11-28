import base64
import csv
import json
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

import database
from evaluation import evaluate_samples, critical_field_metrics
from evaluation_metrics import decision_metrics
from pipeline import ROOT, apply_reviewer_correction, run_and_save
from pdf_evidence import highlighted_pdf
from rules import load_policy


st.set_page_config(page_title="AP Copilot", page_icon="🧾", layout="wide")
database.initialize()

st.markdown("""
<style>
.block-container {max-width: 1480px; padding-top: 1.3rem;}
.hero {padding: 1.1rem 1.3rem; border: 1px solid #eaecf0; border-radius: 14px; background: #fbfcfe;}
.muted {color: #667085;}
[data-testid="stTabs"] button {font-weight: 650;}
[data-testid="stMetric"] {background:#fbfcfe;padding:12px 14px;border:1px solid #eaecf0;border-radius:12px;}
</style>
""", unsafe_allow_html=True)

st.title("🧾 AP Copilot")
st.caption("A guided workspace for extracting, checking, and reviewing supplier invoices")
st.markdown('<div class="hero"><b>Design principle</b> &nbsp; The extraction step reads the document. Deterministic rules make the recommendation. A person handles exceptions.</div>', unsafe_allow_html=True)
st.caption("USD, PO-backed invoices for configured suppliers · fictional data · recommendations only · no payment is initiated")
st.info("Typical flow: **Process invoice → inspect evidence → handle exceptions in Review queue → check results in Evaluation.** Use Setup & policy to manage the fictional vendor and PO records.", icon="➡️")

tab_run, tab_history, tab_review, tab_eval, tab_data = st.tabs(
    ["1 · Process invoice", "2 · Run history", "3 · Review queue", "4 · Evaluation", "5 · Setup & policy"]
)


def decision_color(decision):
    return {"approve": "#067647", "review": "#b54708", "reject": "#b42318"}.get(decision, "#344054")


def risk_score(decision, rules):
    if decision == "reject":
        return 100
    weights = {"urgent_bank_change": 95, "bank": 90, "vendor": 85, "duplicate": 85,
               "possible_duplicate": 75, "po_balance": 70, "approval_threshold_signal": 65,
               "po_line_match": 75, "arithmetic": 65, "line_items": 55, "completeness": 50}
    scores = [weights.get(rule["rule"], 40) for rule in rules if rule["status"] == "review"]
    return max(scores, default=10 if decision == "approve" else 40)


def vendor_email_draft(invoice, review_reasons):
    vendor = (invoice.get("vendor") or {}).get("value") or "Vendor"
    invoice_number = (invoice.get("invoice_number") or {}).get("value") or "the invoice"
    reasons = "\n".join(f"- {reason}" for reason in review_reasons) or "Please confirm the details shown on the invoice."
    return (f"Subject: Action needed for invoice {invoice_number}\n\n"
            f"Hello {vendor},\n\n"
            f"We are reviewing invoice {invoice_number} and need your help with the following item(s):\n{reasons}\n\n"
            "Please reply with the requested clarification or supporting documentation. For any bank detail changes, our AP team will verify the request using the contact details already on file.\n\n"
            "This is a draft for AP review and has not been sent.\n\nRegards,\nAccounts Payable")


def show_run(run_id):
    saved = database.get_run(run_id)
    if not saved:
        st.info("The selected run is no longer available.")
        return
    extracted = json.loads(saved["extracted_json"])
    rules = json.loads(saved["rules_json"])
    status = saved["decision"]
    color = decision_color(status)
    st.markdown(
        f'<div style="padding:15px 18px;border-radius:12px;background:{color}12;border:1px solid {color}55;">'
        f'<span style="font-size:13px;color:{color};font-weight:700;letter-spacing:.04em">RULES RECOMMEND</span>'
        f'<div style="font-size:27px;font-weight:750;color:{color};margin-top:2px">{status.upper()}</div></div>',
        unsafe_allow_html=True,
    )
    st.caption(f"Run {saved['run_id']} · {saved['created_at']} · {saved['filename']}")
    st.caption(f"Extraction: {saved.get('extraction_method') or 'local'} · {saved.get('model_used') or 'local patterns'} · Risk score {risk_score(status, rules)}/100")
    st.caption("Extraction confidence is a support score based on source quotes, value/format checks, and arithmetic consistency; it is not a calibrated probability.")

    labels = ["Vendor", "Invoice", "Invoice date", "PO", "Total"]
    keys = ["vendor", "invoice_number", "invoice_date", "po_number", "total"]
    values = [(extracted.get(key) or {}).get("value") or "—" for key in keys]
    cols = st.columns(len(labels))
    for col, label, value in zip(cols, labels, values):
        col.metric(label, f"${float(value):,.2f}" if label == "Total" and value != "—" else value)

    left, right = st.columns([1.15, 0.85], gap="large")
    with left:
        st.subheader("Decision trace")
        events = json.loads(saved.get("stage_events") or "[]")
        if events:
            for item in events:
                icon = "✅" if item["state"] == "complete" else "⏳" if item["state"] == "running" else "⚠️"
                elapsed = f" · {item['elapsed_ms']:.1f} ms" if item.get("elapsed_ms") is not None else ""
                st.write(f"{icon} **{item['stage']}** — {item['detail']}{elapsed}")
        for rule in rules:
            icon = {"pass": "✅", "review": "⚠️", "reject": "⛔"}.get(rule["status"], "•")
            with st.expander(f"{icon} {rule['rule'].replace('_', ' ').title()} · {rule['status'].upper()}", expanded=rule["status"] != "pass"):
                st.write(rule["reason"])
                if rule.get("evidence"):
                    if rule.get("rule") == "po_line_match":
                        comparisons = rule["evidence"].get("comparisons", [])
                        if comparisons:
                            st.caption("Invoice line compared to PO item schedule and receipt records")
                            st.dataframe(comparisons, hide_index=True, use_container_width=True)
                        issues = rule["evidence"].get("issues", [])
                        if issues:
                            st.write("Line exceptions")
                            st.json(issues)
                        st.caption(f"Documented unit-price and line-amount tolerance: {rule['evidence'].get('price_tolerance_percent', 0)}%")
                    else:
                        st.json(rule["evidence"])
    with right:
        st.subheader("Source document")
        document = saved.get("document")
        if document:
            highlighted, highlight_count = highlighted_pdf(document, extracted)
            encoded = base64.b64encode(highlighted).decode("ascii")
            st.caption(f"Yellow marks show extracted source text; orange marks indicate low confidence. {highlight_count} evidence locations highlighted.")
            components.html(
                f'<iframe title="Invoice PDF" src="data:application/pdf;base64,{encoded}" '
                'width="100%" height="620" style="border:1px solid #eaecf0;border-radius:8px"></iframe>',
                height=630,
                scrolling=False,
            )
        else:
            st.info("PDF preview is unavailable for this older run.")
        with st.expander("Extracted fields and source evidence"):
            for name, field in extracted.items():
                if name == "line_items":
                    st.markdown(f"**Line items ({len(field)})**")
                    if field:
                        st.dataframe([{key: item[key] for key in ("item_code", "description", "quantity", "unit_price", "amount")} for item in field], use_container_width=True, hide_index=True)
                    else:
                        st.caption("No line item rows were extracted.")
                    continue
                st.markdown(f"**{name.replace('_', ' ').title()}:** {field.get('value') or 'Not found'}")
                if field.get("evidence"):
                    st.caption(f"Source: {field['evidence']}")
                if field.get("confidence") is not None:
                    st.caption(f"Extraction confidence: {field['confidence']:.0%}")
    if saved.get("reviewer_action"):
        st.success(f"Reviewer action: {saved['reviewer_action']} · {saved.get('reviewer_comment') or ''}")
        for action in database.review_history(run_id):
            st.caption(f"{action['reviewed_at']} · {action['action']} · {action['comment']}")
    corrections = [item for item in database.list_corrections() if item["run_id"] == run_id]
    if corrections:
        with st.expander("Reviewer correction audit"):
            for item in reversed(corrections):
                st.write(f"**{item['field_name'].replace('_', ' ').title()}:** {item['original_value'] or 'blank'} → {item['corrected_value']} · {item.get('previous_decision') or '—'} → {item.get('new_decision') or '—'}")
                st.caption(f"Reason: {item['correction_note']} · Source: {item.get('source_evidence') or 'not recorded'}")
    if status in {"review", "reject"}:
        reasons = [rule["reason"] for rule in rules if rule["status"] in {"review", "reject"}]
        with st.expander("Draft vendor follow-up · not sent"):
            st.text_area("Draft email", vendor_email_draft(extracted, reasons), height=230, key=f"email-{run_id}")


with tab_run:
    st.subheader("1. Process an invoice")
    st.caption("Choose one source, select how to read it, then process. The recommendation and evidence will appear on the right.")
    select_col, result_col = st.columns([0.8, 1.2], gap="large")
    with select_col:
        demo_files = sorted(p for p in (ROOT / "sample_invoices").glob("*.pdf") if not p.stem.endswith("_source"))
        input_source = st.radio("Invoice source", ["Use a demo invoice", "Upload a PDF"], horizontal=True, key="invoice-source")
        uploaded = None
        scenario = "Choose a scenario…"
        if input_source == "Upload a PDF":
            uploaded = st.file_uploader("Invoice PDF", type=["pdf"], help="Maximum size: 15 MB. A scan needs local Tesseract OCR or Gemini vision to read its image text.")
        else:
            demo_names = [p.name for p in demo_files]
            default_demo = demo_names.index("happy_path.pdf") if "happy_path.pdf" in demo_names else 0
            scenario = st.selectbox("Choose a prepared example", demo_names, index=default_demo)
        extraction_mode = st.radio("Extraction method", [("Improved local / OCR", "local"), ("Hybrid: local → Gemini if uncertain", "hybrid"), ("Gemini PDF vision", "gemini")], format_func=lambda item: item[0], horizontal=True)[1]
        if extraction_mode == "gemini":
            st.warning("The selected PDF will be sent to Google's Gemini API for extraction. Use synthetic invoices for this demo and set GEMINI_API_KEY in your shell; rules still decide the recommendation.")
        elif extraction_mode == "hybrid":
            st.warning("The PDF stays local unless critical fields are missing or uncertain. In that case, hybrid mode sends it to Google's Gemini API. Use synthetic invoices for this demo and set GEMINI_API_KEY in your shell; rules still decide the recommendation.")
        with st.expander("What do these extraction methods do?"):
            st.write("**Local:** reads PDF text and uses Tesseract OCR if installed. **Hybrid:** tries local first, then may send an uncertain PDF to Gemini when an API key is configured. **Gemini:** sends the PDF to Gemini for extraction. In every mode, local rules—not the model—make the recommendation.")
        process = st.button("Process invoice and show recommendation", type="primary", use_container_width=True)
        if process:
            if input_source == "Upload a PDF" and uploaded is None:
                st.warning("Choose a PDF to upload first.")
            elif input_source == "Use a demo invoice" and scenario == "Choose a scenario…":
                st.warning("Choose a prepared example first.")
            else:
                if input_source == "Upload a PDF":
                    filename, content = uploaded.name, uploaded.getvalue()
                else:
                    sample = ROOT / "sample_invoices" / scenario
                    filename, content = sample.name, sample.read_bytes()
                try:
                    with st.status("Processing invoice…", expanded=True) as progress:
                        def update_stage(stage, state, detail):
                            icon = "✅" if state == "complete" else "⏳"
                            progress.write(f"{icon} **{stage}** — {detail}")
                        result = run_and_save(filename, content, on_stage=update_stage, extraction_mode=extraction_mode)
                        progress.update(label="Invoice processing complete", state="complete", expanded=False)
                    if result.get("already_processed"):
                        st.info("This exact PDF was already processed with this extraction method. Showing its original run to avoid a duplicate run.")
                    st.session_state["active_run"] = result["run_id"]
                except (ValueError, OSError) as exc:
                    st.error(str(exc))
                except Exception:
                    st.error("The invoice could not be processed. Review the file and try again; technical details are not shown in the reviewer screen.")
    with result_col:
        active = st.session_state.get("active_run")
        if active:
            show_run(active)
        else:
            st.markdown("### Invoice recommendation and evidence appear here")
            st.write("After processing, this panel shows the recommendation, each rule result, the invoice PDF, and the source evidence for extracted values.")


with tab_history:
    st.subheader("2. Run history")
    st.caption("A searchable audit list of invoices processed on this machine, with summary counts and the full decision trace.")
    runs = database.list_runs()
    if not runs:
        st.info("No saved runs yet. Process an invoice to create the audit history.")
    else:
        decisions = [r["decision"] for r in runs]
        approved = decisions.count("approve")
        reviewed = decisions.count("review")
        rejected = decisions.count("reject")
        flagged_dollars = sum(float(r["total"] or 0) for r in runs if r["decision"] != "approve")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total processed", len(runs))
        m2.metric("Auto-approval rate", f"{approved / len(runs):.1%}", delta=f"{approved} invoices")
        m3.metric("Review rate", f"{reviewed / len(runs):.1%}", delta=f"{reviewed} invoices")
        m4.metric("Dollars flagged", f"${flagged_dollars:,.2f}")
        st.caption("Flagged amount is the sum of invoice totals recommended for review or rejection; repeated legitimate invoices may be included.")
        st.bar_chart({"Runs": {"Approve": approved, "Review": reviewed, "Reject": rejected}})
        approved_dollars = sum(float(r["total"] or 0) for r in runs if r["decision"] == "approve")
        avg_seconds = (sum(float(r.get("processing_ms") or 0) for r in runs) / max(len(runs), 1)) / 1000
        current_policy = load_policy()
        minutes_saved = max(0.0, len(runs) * float(current_policy["manual_baseline_minutes"]) - sum(float(r.get("processing_ms") or 0) for r in runs) / 60000)
        k1, k2, k3 = st.columns(3)
        k1.metric("Dollars auto-approved", f"${approved_dollars:,.2f}")
        k2.metric("Average app processing", f"{avg_seconds:.2f} sec / invoice")
        k3.metric("Estimated AP time saved", f"{minutes_saved / 60:.2f} hours", help=f"Assumes {current_policy['manual_baseline_minutes']} minutes of manual handling per invoice. Estimate only.")
        correction_count = len(database.list_corrections())
        st.metric("Reviewer field corrections logged", correction_count)
        reason_counts = {}
        for run in runs:
            for rule in json.loads(run["rules_json"]):
                if rule["status"] in {"review", "reject"}:
                    reason_counts[rule["rule"].replace("_", " ")] = reason_counts.get(rule["rule"].replace("_", " "), 0) + 1
        if reason_counts:
            st.subheader("Most common review / reject reasons")
            st.bar_chart(dict(sorted(reason_counts.items(), key=lambda item: item[1], reverse=True)[:8]))
        last_evaluation = database.latest_evaluation()
        if last_evaluation:
            st.info(f"Last evaluated: {last_evaluation['evaluated_at']} · {last_evaluation['decisions_correct']}/{last_evaluation['processed_cases']} decisions matched · mode: {last_evaluation['extraction_mode']}")
        else:
            st.info("Last tested: no evaluation run recorded yet. Use the Evaluation tab to create the scorecard.")

        search = st.text_input("Filter by vendor or invoice number")
        selected_decisions = st.multiselect("Recommendation", ["approve", "review", "reject"], default=["approve", "review", "reject"])
        filtered = [r for r in runs if r["decision"] in selected_decisions and search.casefold() in f"{r['vendor'] or ''} {r['invoice_number'] or ''}".casefold()]
        st.dataframe([{"Run ID": r["run_id"], "Processed": r["created_at"], "Vendor": r["vendor"] or "Unknown", "Invoice": r["invoice_number"] or "—", "Date": r.get("invoice_date") or "—", "Total": r["total"], "Recommendation": r["decision"].upper(), "Reviewer action": r["reviewer_action"] or "Pending"} for r in filtered], use_container_width=True, hide_index=True)
        run_ids = [r["run_id"] for r in filtered]
        if run_ids:
            selected_run = st.selectbox("Open run details", run_ids)
            if st.button("Show selected run"):
                st.session_state["history_detail"] = selected_run
            if st.session_state.get("history_detail") == selected_run:
                show_run(selected_run)
    failures = database.list_failures()
    if failures:
        with st.expander(f"Failed attempts ({len(failures)})"):
            st.dataframe([{"Attempted": r["attempted_at"], "Filename": r["filename"], "Stage": r["stage"], "Message": r["message"]} for r in failures], use_container_width=True, hide_index=True)


with tab_review:
    st.subheader("3. Review queue")
    st.caption("Only pending invoices recommended for Review appear here. Inspect the reasons, correct extraction errors with a source quote, then record a separate human decision with a comment.")
    pending = [r for r in database.list_runs() if r["decision"] == "review" and not r["reviewer_action"]]
    pending.sort(key=lambda row: (risk_score(row["decision"], json.loads(row["rules_json"])), float(row["total"] or 0)), reverse=True)
    if not pending:
        st.success("No invoices are waiting for review.")
    for row in pending:
        details = json.loads(row["rules_json"])
        flags = [r["reason"] for r in details if r["status"] == "review"]
        with st.container(border=True):
            st.markdown(f"**{row['vendor'] or 'Unknown vendor'}** · {row['invoice_number'] or 'No invoice number'} · ${float(row['total'] or 0):,.2f}")
            st.write(" · ".join(flags))
            st.caption(f"Priority score: {risk_score(row['decision'], details)}/100 · sorted by risk, then invoice amount")
            extracted_record = json.loads(row["extracted_json"])
            correction_fields = ["vendor", "invoice_number", "invoice_date", "po_number", "currency", "subtotal", "tax", "total", "bank_last4"]
            with st.expander("Correct an extracted field and rerun checks"):
                with st.form(f"correction-form-{row['run_id']}"):
                    corrected_field = st.selectbox("Field", correction_fields, key=f"correction-field-{row['run_id']}")
                    original_field = extracted_record.get(corrected_field) or {}
                    corrected = st.text_input("Correct value", value=original_field.get("value") or "", key=f"corrected-{row['run_id']}")
                    source_quote = st.text_area("Exact source quote (include the field label)", value=original_field.get("evidence") or "", key=f"quote-{row['run_id']}")
                    correction_note = st.text_input("Why did you correct it?", key=f"correction-note-{row['run_id']}")
                    save_correction = st.form_submit_button("Apply correction and rerun policy")
                    if save_correction:
                        try:
                            outcome = apply_reviewer_correction(row["run_id"], corrected_field, corrected,
                                source_quote, correction_note)
                            st.success(f"Correction saved and policy checks rerun. Current rules recommend {outcome['decision'].upper()}; a reviewer must still record any human decision.")
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
            comment = st.text_input("Reviewer comment (required)", key=f"comment-{row['run_id']}")
            approve_col, reject_col = st.columns(2)
            if approve_col.button("Record reviewer approval", key=f"approve-{row['run_id']}"):
                if not comment.strip():
                    st.error("Add a comment before recording the reviewer action.")
                else:
                    database.review_run(row["run_id"], "Approved by reviewer", comment.strip())
                    st.rerun()
            if reject_col.button("Record reviewer rejection", key=f"reject-{row['run_id']}"):
                if not comment.strip():
                    st.error("Add a comment before recording the reviewer action.")
                else:
                    database.review_run(row["run_id"], "Rejected by reviewer", comment.strip())
                    st.rerun()


with tab_eval:
    st.subheader("4. Evaluation")
    st.write("Run the prepared, fictional development examples through the same extractor and policy engine. Evaluation is isolated: it does not add those examples to invoice history.")
    evaluation_mode = st.radio("Evaluation extractor", [("Improved local / OCR", "local"), ("Hybrid: local → Gemini if uncertain", "hybrid"), ("Gemini PDF vision", "gemini")], format_func=lambda item: item[0], horizontal=True, key="evaluation-mode")
    if evaluation_mode[1] == "gemini":
        st.warning("Gemini evaluation sends each sample PDF to Google and may use your free-tier quota. Use synthetic invoices only. Cached extractions are reused.")
    if st.button("Run evaluation", type="primary"):
        with st.spinner("Processing prepared cases…"):
            rows = evaluate_samples(evaluation_mode[1])
            processed = sum(row["actual"] != "error" for row in rows)
            decisions_correct = sum(row["correct"] for row in rows)
            fields = [field for row in rows for field in row["fields"].values()]
            fields_correct = sum(field["correct"] for field in fields)
            labels = ["approve", "review", "reject"]
            confusion = {expected: {actual: 0 for actual in labels + ["error"]} for expected in labels}
            for row in rows:
                confusion[row["expected"]][row["actual"] if row["actual"] in labels else "error"] += 1
            evaluation = {"extraction_mode": evaluation_mode[1], "total_cases": len(rows), "processed_cases": processed,
                          "decisions_correct": decisions_correct, "fields_correct": fields_correct,
                          "fields_total": len(fields), "confusion": confusion, "details": rows}
            database.save_evaluation(evaluation)
            st.session_state["evaluation"] = rows
    rows = st.session_state.get("evaluation")
    if rows:
        decision_correct = sum(row["correct"] for row in rows)
        processed = sum(row["actual"] != "error" for row in rows)
        fields = [field for row in rows for field in row["fields"].values()]
        fields_correct = sum(field["correct"] for field in fields)
        quality = decision_metrics(rows)
        a, b, c, d, e = st.columns(5)
        a.metric("Decision accuracy", f"{decision_correct}/{processed} ({decision_correct / processed:.0%})" if processed else "No cases processed")
        b.metric("Field extraction accuracy", f"{fields_correct}/{len(fields)} ({fields_correct / len(fields):.0%})" if fields else "No labeled fields")
        c.metric("False approvals", f"{quality['false_approvals']}/{quality['false_approval_denominator']}")
        d.metric("Approval recall", f"{quality['correct_approvals']}/{quality['expected_approvals']} ({quality['approval_recall']:.0%})" if quality["expected_approvals"] else "No expected approvals")
        e.metric("Approval coverage", f"{quality['predicted_approvals']}/{quality['total_cases']} ({quality['approval_coverage']:.0%})" if quality["total_cases"] else "No cases")
        st.caption(f"Predicted reviews: {quality['review_count']}/{quality['total_cases']} ({quality['review_rate']:.0%}) · Approval precision: {quality['approval_precision']:.0%}" if quality["approval_precision"] is not None else f"Predicted reviews: {quality['review_count']}/{quality['total_cases']} ({quality['review_rate']:.0%}) · Approval precision: undefined because no invoices were approved.")
        st.dataframe([{"Invoice": r["file"], "Expected": r["expected"].upper(), "Actual": r["actual"].upper(), "Decision": "Match" if r["correct"] else "Mismatch", "Scenario": r["note"], "Routing reasons": "; ".join(f"{rule['rule']}: {rule['reason']}" for rule in r.get("review_reasons", [])), "Error": r.get("error") or ""} for r in rows], use_container_width=True, hide_index=True)
        labels = ["approve", "review", "reject"]
        matrix = {expected: {actual: 0 for actual in labels + ["error"]} for expected in labels}
        for row in rows:
            actual_status = row["actual"] if row["actual"] in labels else "error"
            matrix[row["expected"]][actual_status] += 1
        st.caption("Confusion matrix · rows are expected outcomes, columns are actual outcomes")
        st.dataframe([{"Expected \\ Actual": label, **{key.upper(): matrix[label][key] for key in labels + ["error"]}} for label in labels], hide_index=True)
        st.markdown("**Critical-field extraction accuracy**")
        st.caption("Each denominator includes only invoices with an explicit label. The line-items row measures extracted item count, not item-by-item value accuracy. A source quote is retained and checked for every extracted item.")
        st.dataframe([{"Field": item["field"], "Correct / labeled": f'{item["correct"]} / {item["labeled"]}', "Accuracy": f'{item["accuracy"]:.0%}' if item["accuracy"] is not None else "N/A"} for item in critical_field_metrics(rows)], hide_index=True, use_container_width=True)
        field_misses = [{"Invoice": row["file"], "Field": name, "Expected": result["expected"], "Actual": result["actual"]} for row in rows for name, result in row["fields"].items() if not result["correct"]]
        if field_misses:
            st.warning("Field-level mismatches found; inspect the extraction patterns before relying on those fields.")
            st.dataframe(field_misses, hide_index=True, use_container_width=True)
        else:
            st.success("All labeled sample fields matched their expected values.")


with tab_data:
    st.subheader("5. Setup & policy")
    st.caption("Edit the demo supplier, PO, PO-line, receiving, and routing settings used for future invoice runs. These are local fictional records.")
    st.write("These fictional vendor, PO, and policy records feed the matching rules. Changes are written to local project files and apply to the next invoice run.")

    with (ROOT / "data/vendors.csv").open(newline="", encoding="utf-8") as stream:
        vendor_rows = list(csv.DictReader(stream))
    with (ROOT / "data/pos.csv").open(newline="", encoding="utf-8") as stream:
        po_rows = list(csv.DictReader(stream))
    with (ROOT / "data/po_lines.csv").open(newline="", encoding="utf-8") as stream:
        po_line_rows = list(csv.DictReader(stream))

    st.subheader("Vendor profiles")
    st.dataframe([{key: vendor.get(key, "") for key in ("vendor_id", "legal_name", "vendor_status", "approved", "service_category", "risk_tier", "payment_terms", "internal_owner")} for vendor in vendor_rows], use_container_width=True, hide_index=True)
    for vendor in vendor_rows:
        with st.expander(f"{vendor['vendor_id']} · {vendor['legal_name']} — full profile"):
            st.json(vendor, expanded=False)

    st.subheader("Purchase orders")
    st.dataframe([{key: po.get(key, "") for key in ("po_number", "vendor_id", "amount", "amount_invoiced", "line_baseline_reconciled", "status", "department", "cost_center", "delivery_due")} for po in po_rows], use_container_width=True, hide_index=True)
    st.caption("A nonzero opening invoiced balance must have verified item quantities before automatic approval. Set line_baseline_reconciled only after entering the source-backed quantity already invoiced for every PO line.")
    st.caption("PO line schedules and receiving records are used by the policy engine to compare item codes, ordered and received quantities, unit prices, and line totals. Exceptions appear in each invoice's decision trace.")
    for po in po_rows:
        with st.expander(f"{po['po_number']} · {po['description']} — approval and delivery details"):
            st.json(po, expanded=False)
            lines = [line for line in po_line_rows if line["po_number"] == po["po_number"]]
            if lines:
                st.caption("Authorized PO line schedule and receiving/service references")
                st.dataframe(lines, use_container_width=True, hide_index=True)
            else:
                st.info("No line-level schedule is recorded for this PO.")

    with st.expander("Edit vendor master", expanded=False):
        vendor_edits = st.data_editor(vendor_rows, use_container_width=True, hide_index=True, num_rows="dynamic", key="vendor-editor")
        if st.button("Save vendor master"):
            required_columns = list(vendor_rows[0].keys()) if vendor_rows else ["vendor_id", "legal_name", "approved", "currency", "bank_account_last4", "tax_id", "remit_address", "ap_email", "phone", "payment_terms"]
            edited_rows = vendor_edits.to_dict(orient="records") if hasattr(vendor_edits, "to_dict") else vendor_edits
            if any(not row.get("vendor_id") or not row.get("legal_name") for row in edited_rows):
                st.error("Every vendor row needs a vendor ID and legal name.")
            else:
                with (ROOT / "data/vendors.csv").open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=required_columns)
                    writer.writeheader()
                    writer.writerows([{key: row.get(key, "") for key in required_columns} for row in edited_rows])
                st.success("Vendor master saved.")
                st.rerun()

    with st.expander("Edit purchase orders", expanded=False):
        po_edits = st.data_editor(po_rows, use_container_width=True, hide_index=True, num_rows="dynamic", key="po-editor")
        if st.button("Save purchase orders"):
            required_columns = list(po_rows[0].keys()) if po_rows else ["po_number", "vendor_id", "amount", "amount_invoiced", "status", "currency", "po_date", "description", "department", "requester", "delivery_due"]
            edited_rows = po_edits.to_dict(orient="records") if hasattr(po_edits, "to_dict") else po_edits
            if any(not row.get("po_number") or not row.get("vendor_id") for row in edited_rows):
                st.error("Every PO row needs a PO number and vendor ID.")
            else:
                with (ROOT / "data/pos.csv").open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=required_columns)
                    writer.writeheader()
                    writer.writerows([{key: row.get(key, "") for key in required_columns} for row in edited_rows])
                st.success("Purchase orders saved.")
                st.rerun()

    with st.expander("Edit PO line schedules and receiving references", expanded=False):
        line_edits = st.data_editor(po_line_rows, use_container_width=True, hide_index=True, num_rows="dynamic", key="po-line-editor")
        if st.button("Save PO line schedules"):
            line_columns = list(po_line_rows[0].keys()) if po_line_rows else ["po_number", "line_number", "item_code", "description", "category", "quantity_ordered", "unit", "unit_price", "line_total", "quantity_received", "receipt_or_service_reference", "line_status", "receiving_required", "quantity_invoiced_before_app"]
            edited_lines = line_edits.to_dict(orient="records") if hasattr(line_edits, "to_dict") else line_edits
            po_flags = {row["po_number"]: str(row.get("line_baseline_reconciled", "false")).casefold() == "true" for row in po_rows}
            baseline_missing = [line.get("item_code", "?") for line in edited_lines
                if float(next((po.get("amount_invoiced") for po in po_rows if po["po_number"] == line.get("po_number")), 0) or 0) > 0
                and po_flags.get(line.get("po_number"), False)
                and not str(line.get("quantity_invoiced_before_app", "")).strip()]
            if any(not line.get("po_number") or not line.get("item_code") for line in edited_lines):
                st.error("Every PO line needs a PO number and item code.")
            elif baseline_missing:
                st.error("A PO marked line-baseline reconciled needs a source-backed opening invoiced quantity for every line. Missing: " + ", ".join(baseline_missing))
            else:
                with (ROOT / "data/po_lines.csv").open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=line_columns)
                    writer.writeheader()
                    writer.writerows([{key: line.get(key, "") for key in line_columns} for line in edited_lines])
                st.success("PO line schedules saved.")
                st.rerun()

    st.subheader("Editable decision policy")
    active_policy = load_policy()
    with st.form("policy-settings"):
        p1, p2, p3 = st.columns(3)
        threshold = p1.number_input("Approval threshold ($)", min_value=1.0, value=float(active_policy["approval_threshold"]), step=500.0)
        tolerance = p2.number_input("PO overage review tolerance (%)", min_value=0.0, value=float(active_policy["tolerances"]["po_overage_review_percent"]), step=0.5)
        major_tolerance = p3.number_input("Major variance flag (%)", min_value=0.0, value=float(active_policy["tolerances"]["po_overage_major_percent"]), step=0.5)
        confidence = st.slider("Minimum extraction confidence for critical fields", 0.0, 1.0, float(active_policy["confidence_review_threshold"]), 0.05)
        baseline = st.number_input("Assumed manual processing minutes per invoice", min_value=0.1, value=float(active_policy["manual_baseline_minutes"]), step=1.0)
        save_policy = st.form_submit_button("Save policy")
        if save_policy:
            if major_tolerance < tolerance:
                st.error("Major variance threshold must be at least the review tolerance.")
            else:
                active_policy["approval_threshold"] = threshold
                active_policy["confidence_review_threshold"] = confidence
                active_policy["manual_baseline_minutes"] = baseline
                active_policy["tolerances"]["po_overage_review_percent"] = tolerance
                active_policy["tolerances"]["po_overage_major_percent"] = major_tolerance
                (ROOT / "config/policy.json").write_text(json.dumps(active_policy, indent=2) + "\n", encoding="utf-8")
                st.success("Policy saved. New runs will use these settings.")
                st.rerun()
    with st.expander("Full active policy JSON"):
        st.json(active_policy)
    st.divider()
    st.subheader("Policy assumptions and limits")
    st.markdown((ROOT / "assumptions.md").read_text(encoding="utf-8"))
