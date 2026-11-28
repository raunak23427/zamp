import hashlib
import csv
import json
import uuid
import time
import os
import re
import shutil
from pathlib import Path

import database
from extract import extract_invoice, extract_text, extract_text_with_ocr, extract_with_gemini, validate_extraction_evidence
from models import FieldValue, InvoiceData
from rules import load_policy, run_rules

ROOT = Path(__file__).parent


def _local_extractor_profile():
    """Include OCR availability in cache identity so enabling OCR refreshes old blanks."""
    return "local-patterns-v5-tesseract" if shutil.which("tesseract") else "local-patterns-v5-no-tesseract"


def _records(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def run_invoice(filename: str, content: bytes, prior_runs=None, on_stage=None, extraction_mode="local"):
    started = time.perf_counter()
    def emit(stage, state, detail):
        if on_stage:
            on_stage(stage, state, detail)

    emit("File validation", "running", "Checking file type, size, and payload.")
    if not content:
        raise ValueError("The uploaded file is empty.")
    if len(content) > load_policy()["max_upload_bytes"]:
        raise ValueError("File is larger than the 15 MB demo limit.")
    if Path(filename).suffix.lower() != ".pdf":
        raise ValueError("Upload a PDF invoice.")
    emit("File validation", "complete", f"Accepted PDF · {len(content) / 1024:.1f} KB.")
    emit("Text extraction", "running", "Reading selectable text from the PDF.")
    text = extract_text(filename, content)
    if text.strip():
        emit("Text extraction", "complete", f"Read {len(text)} characters from the document.")
    else:
        emit("Text extraction", "complete", "No selectable text layer found; trying configured visual extraction path.")

    extraction_warning = None
    # Sparse text layers (for example, a searchable footer over a scanned page)
    # can exceed the length threshold while containing none of the invoice.
    # Try OCR when the text is short or extraction cannot find critical facts
    # or any item rows. OCR output is still evidence-checked below.
    preliminary = extract_invoice(text) if text.strip() else InvoiceData()
    critical_for_ocr = ("vendor", "invoice_number", "invoice_date", "po_number", "currency", "total", "bank_last4")
    missing_from_text = [name for name in critical_for_ocr if not getattr(preliminary, name).value]
    should_try_ocr = len(text.strip()) < 80 or missing_from_text or not preliminary.line_items
    if should_try_ocr and extraction_mode in {"local", "gemini", "hybrid"}:
        try:
            ocr_text = extract_text_with_ocr(content)
            if ocr_text.strip():
                text = (text.rstrip() + "\n" + ocr_text).strip() if text.strip() else ocr_text
                emit("Text extraction", "complete", f"OCR read {len(text)} characters for extraction or evidence verification.")
            else:
                extraction_warning = "OCR ran but returned no readable text. Review the PDF manually or use Gemini PDF vision."
                emit("Text extraction", "complete", extraction_warning)
        except ValueError as exc:
            extraction_warning = str(exc)
            emit("Text extraction", "complete", extraction_warning)
        except Exception:
            extraction_warning = "OCR failed while reading this scan. Review the PDF manually or use Gemini PDF vision."
            emit("Text extraction", "complete", extraction_warning)

    model_used = os.getenv("GEMINI_MODEL", "gemini-2.5-flash") if extraction_mode == "gemini" else _local_extractor_profile()
    cached = database.get_cached_extraction(hashlib.sha256(content).hexdigest(), extraction_mode, model_used)
    method_label = {"local": "improved local patterns and OCR fallback", "gemini": "Gemini PDF vision", "hybrid": "local extraction with conditional Gemini fallback"}.get(extraction_mode)
    if not method_label:
        raise ValueError("Choose local extraction, Gemini vision, or hybrid extraction.")
    emit("Field extraction", "running", f"Extracting structured fields with {method_label}.")
    if cached:
        invoice = InvoiceData.model_validate(cached)
        emit("Field extraction", "complete", "Loaded a cached extraction for this exact file and extractor configuration.")
    elif extraction_mode == "gemini":
        invoice, model_used = extract_with_gemini(filename, content)
        database.cache_extraction(hashlib.sha256(content).hexdigest(), extraction_mode, model_used, invoice.model_dump())
        emit("Field extraction", "complete", f"Gemini {model_used} returned schema-validated fields and evidence.")
    elif extraction_mode == "local":
        invoice = extract_invoice(text) if text.strip() else InvoiceData()
        database.cache_extraction(hashlib.sha256(content).hexdigest(), extraction_mode, model_used, invoice.model_dump())
        emit("Field extraction", "complete", "Structured fields validated; unreadable or missing fields remain blank rather than guessed.")
    elif extraction_mode == "hybrid":
        invoice = extract_invoice(text) if text.strip() else InvoiceData()
        critical = ("vendor", "invoice_number", "invoice_date", "po_number", "currency", "subtotal", "tax", "total", "bank_last4")
        weak = [name for name in critical if not getattr(invoice, name).value or getattr(invoice, name).confidence < 0.75]
        # Local extraction assigns support scores in its own validation pass.
        validate_extraction_evidence(invoice, text, "local")
        weak = [name for name in critical if not getattr(invoice, name).value or getattr(invoice, name).confidence < 0.75]
        if weak and os.getenv("GEMINI_API_KEY"):
            try:
                model_invoice, model_used = extract_with_gemini(filename, content)
                validate_extraction_evidence(model_invoice, text, "gemini")
                # Keep well-supported local values; use Gemini only to fill
                # missing/weak fields and line items, retaining quote evidence.
                for name in InvoiceData.model_fields:
                    if name == "line_items":
                        if not invoice.line_items and model_invoice.line_items:
                            invoice.line_items = model_invoice.line_items
                        continue
                    current, alternate = getattr(invoice, name), getattr(model_invoice, name)
                    if (not current.value or current.confidence < 0.75) and alternate.value and alternate.confidence >= current.confidence:
                        setattr(invoice, name, alternate)
                model_used = f"local+{model_used}"
                emit("Field extraction", "complete", f"Local extraction had uncertain critical fields ({', '.join(weak)}); Gemini supplied a validated fallback candidate.")
            except ValueError as exc:
                extraction_warning = f"Hybrid fallback unavailable: {exc}"
                emit("Field extraction", "complete", f"Using local results; {extraction_warning}")
        else:
            if weak and not os.getenv("GEMINI_API_KEY"):
                extraction_warning = f"Local extraction left uncertain critical fields ({', '.join(weak)}); Gemini fallback is not configured."
            emit("Field extraction", "complete", "Local extraction completed; " + (extraction_warning or "critical fields were supported locally."))
        database.cache_extraction(hashlib.sha256(content).hexdigest(), extraction_mode, model_used, invoice.model_dump())
    else:
        raise ValueError("Choose local extraction or Gemini vision extraction.")
    emit("Evidence validation", "running", "Checking extracted values and line items against their quoted source evidence.")
    evidence_issues = validate_extraction_evidence(invoice, text, "gemini" if "gemini" in model_used else "local")
    emit("Evidence validation", "complete", f"Checked quoted evidence; {len(evidence_issues)} field or line-item evidence issue(s).")
    vendors, pos = _records(ROOT / "data/vendors.csv"), _records(ROOT / "data/pos.csv")
    po_lines = _records(ROOT / "data/po_lines.csv")
    runs = prior_runs if prior_runs is not None else database.list_runs()
    # Convert stored JSON rows to the fields used by duplicate matching.
    normalized_prior = []
    current_hash = hashlib.sha256(content).hexdigest()
    for item in runs:
        if item.get("file_hash") == current_hash:
            continue
        if "extracted_json" in item:
            data = json.loads(item["extracted_json"])
            item = {**item,
                "vendor": (data.get("vendor") or {}).get("value"),
                "invoice_number": (data.get("invoice_number") or {}).get("value"),
                "po_number": (data.get("po_number") or {}).get("value"),
                "total": (data.get("total") or {}).get("value"),
                "invoice_date": (data.get("invoice_date") or {}).get("value"),
                "line_items": data.get("line_items") or []}
        normalized_prior.append(item)
    emit("Policy checks", "running", "Applying vendor, bank, duplicate, PO, date, currency, and arithmetic rules.")
    decision, checks, vendor, po = run_rules(invoice, vendors, pos, normalized_prior, document_text=text, po_lines=po_lines,
                                             extraction_warning=extraction_warning, evidence_issues=evidence_issues)
    emit("Policy checks", "complete", f"Completed {len(checks)} deterministic checks.")
    emit("Recommendation", "complete", f"Rules recommend {decision.upper()}.")
    return {
        "run_id": str(uuid.uuid4())[:8].upper(), "created_at": database.now_iso(),
        "filename": Path(filename).name, "file_hash": hashlib.sha256(content).hexdigest(),
        "vendor": invoice.vendor.value, "invoice_number": invoice.invoice_number.value,
        "invoice_date": invoice.invoice_date.value,
        "total": float(invoice.total.value) if invoice.total.value else None,
        "decision": decision, "extracted": invoice.model_dump(),
        "rules": [r.model_dump() for r in checks], "text_content": text,
        "document": content,
        "extraction_method": extraction_mode, "model_used": model_used,
        "processing_ms": round((time.perf_counter() - started) * 1000, 1),
        "matched_vendor": vendor, "matched_po": po,
    }


def run_and_save(filename, content, on_stage=None, extraction_mode="local"):
    digest = hashlib.sha256(content).hexdigest()
    existing = database.get_run_by_hash(digest, extraction_mode)
    if existing:
        return {"run_id": existing["run_id"], "already_processed": True}
    events = []
    started_at = {}

    def emit(stage, state, detail):
        now = time.perf_counter()
        if state == "running":
            started_at[stage] = now
        elapsed = round((now - started_at[stage]) * 1000, 1) if state == "complete" and stage in started_at else None
        events.append({"stage": stage, "state": state, "detail": detail, "elapsed_ms": elapsed})
        if on_stage:
            on_stage(stage, state, detail)

    try:
        result = run_invoice(filename, content, on_stage=emit, extraction_mode=extraction_mode)
    except ValueError as exc:
        database.record_failure(Path(filename).name, digest, "input or extraction", str(exc))
        raise
    except Exception:
        database.record_failure(Path(filename).name, digest, "processing", "Unexpected processing error; technical details withheld.")
        raise
    result["stage_events"] = events
    emit("Audit log", "running", "Saving extracted data, rule outcomes, and recommendation.")
    database.save_run(result)
    emit("Audit log", "complete", f"Saved run {result['run_id']} to local history.")
    result["stage_events"] = events
    database.update_stage_events(result["run_id"], events)
    return result


def apply_reviewer_correction(run_id, field_name, corrected_value, source_evidence, note):
    """Verify a quoted correction, rerun deterministic checks, and save an audit revision."""
    allowed = {"vendor", "invoice_number", "invoice_date", "po_number", "currency",
               "subtotal", "tax", "total", "bank_last4"}
    if field_name not in allowed:
        raise ValueError("This field cannot be corrected in the review queue.")
    if not corrected_value.strip() or not source_evidence.strip() or not note.strip():
        raise ValueError("Enter a corrected value, an exact source quote, and a reason.")
    saved = database.get_run(run_id)
    if not saved:
        raise ValueError("The invoice run no longer exists.")
    text = saved.get("text_content") or ""
    if source_evidence not in text:
        raise ValueError("The evidence quote must exactly match text extracted from this PDF. Copy the full labeled line.")

    candidate = getattr(extract_invoice(source_evidence), field_name).value
    if not candidate:
        raise ValueError("The quoted text does not contain a recognizable value for this field. Include its label in the quote.")
    if field_name in {"subtotal", "tax", "total"}:
        wanted = extract_invoice(f"{field_name.title()}: {corrected_value}")
        normalized = getattr(wanted, field_name).value
    elif field_name == "invoice_date":
        normalized = extract_invoice(f"Invoice Date: {corrected_value}").invoice_date.value
    elif field_name == "bank_last4":
        normalized = re.sub(r"\D", "", corrected_value)[-4:] if re.search(r"\d{4}", corrected_value) else None
    elif field_name == "currency":
        normalized = corrected_value.strip().upper()
    else:
        normalized = corrected_value.strip()
    if not normalized or str(candidate).casefold() != str(normalized).casefold():
        raise ValueError(f"The corrected {field_name.replace('_', ' ')} does not agree with the cited source quote.")

    invoice = InvoiceData.model_validate(json.loads(saved["extracted_json"]))
    current = getattr(invoice, field_name)
    old_value = current.value
    setattr(invoice, field_name, FieldValue(value=str(candidate), confidence=0.98, evidence=source_evidence))
    evidence_issues = validate_extraction_evidence(invoice, text, "local")
    vendors = _records(ROOT / "data/vendors.csv")
    pos = _records(ROOT / "data/pos.csv")
    po_lines = _records(ROOT / "data/po_lines.csv")
    prior_runs = []
    for item in database.list_runs():
        if item["run_id"] == run_id:
            continue
        extracted = json.loads(item["extracted_json"])
        prior_runs.append({**item, "vendor": (extracted.get("vendor") or {}).get("value"),
            "invoice_number": (extracted.get("invoice_number") or {}).get("value"),
            "po_number": (extracted.get("po_number") or {}).get("value"),
            "total": (extracted.get("total") or {}).get("value"),
            "invoice_date": (extracted.get("invoice_date") or {}).get("value"),
            "line_items": extracted.get("line_items") or []})
    decision, checks, _, _ = run_rules(invoice, vendors, pos, prior_runs,
        document_text=text, po_lines=po_lines, evidence_issues=evidence_issues)
    # Keep any technical readability/fallback hold from the initial run.
    old_rules = json.loads(saved["rules_json"])
    for rule in old_rules:
        if rule["rule"] == "document_readability" and not any(x.rule == "document_readability" for x in checks):
            from models import RuleResult
            checks.append(RuleResult.model_validate(rule))
            if decision == "approve":
                decision = "review"
    database.apply_correction(run_id, field_name, old_value, str(candidate), note.strip(),
        source_evidence, json.dumps(invoice.model_dump()),
        json.dumps([item.model_dump() for item in checks]), decision,
        invoice.vendor.value, invoice.invoice_number.value, invoice.invoice_date.value,
        float(invoice.total.value) if invoice.total.value else None)
    return {"decision": decision, "old_value": old_value, "new_value": candidate}
