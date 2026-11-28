"""Check development text fixtures against their labels and the active policy."""
import csv
import json
from decimal import Decimal, InvalidOperation

from extract import extract_invoice, validate_extraction_evidence
from pipeline import ROOT
from rules import run_rules


def records(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def truth_mismatches(invoice, truth):
    misses = []
    for field, expected in truth.items():
        if field == "line_item_count":
            actual = len(invoice.line_items)
            if actual != expected:
                misses.append(f"line_item_count expected {expected}, extracted {actual}")
            continue
        if field in {"subtotal", "tax", "shipping", "other_charges", "total"}:
            actual = getattr(invoice, field).value
            if expected is None:
                if actual is not None:
                    misses.append(f"{field} expected blank, extracted {actual}")
            else:
                try:
                    if actual is None or Decimal(actual) != Decimal(str(expected)):
                        misses.append(f"{field} expected {expected}, extracted {actual}")
                except InvalidOperation:
                    misses.append(f"{field} expected numeric {expected}, extracted {actual}")
        else:
            actual = getattr(invoice, field).value
            if actual != expected:
                misses.append(f"{field} expected {expected!r}, extracted {actual!r}")
    return misses


def validate_development_fixtures():
    expected_cases = json.loads((ROOT / "expected.json").read_text(encoding="utf-8"))
    vendors = records(ROOT / "data/vendors.csv")
    pos = records(ROOT / "data/pos.csv")
    po_lines = records(ROOT / "data/po_lines.csv")

    parsed = {}
    failures = []
    for case in expected_cases:
        stem = case["file"].removesuffix(".pdf")
        source_path = ROOT / "sample_invoices" / f"{stem}.txt"
        if not source_path.exists():
            source_path = ROOT / "sample_invoices" / f"{stem}_source.txt"
        if not source_path.exists() and stem == "photo_blurry_scan":
            source_path = ROOT / "sample_invoices" / "photo_scan_source.txt"
        if not source_path.exists():
            failures.append(f"{case['file']}: source text fixture is missing")
            continue
        text = source_path.read_text(encoding="utf-8")
        invoice = extract_invoice(text)
        parsed[case["file"]] = (invoice, text)
        for mismatch in truth_mismatches(invoice, case.get("truth", {})):
            failures.append(f"{case['file']}: {mismatch}")

    if failures:
        raise ValueError("Fixture fact checks failed:\n- " + "\n- ".join(failures))

    happy, happy_text = parsed["happy_path.pdf"]
    seed_decision = run_rules(happy, vendors, pos, [], document_text=happy_text,
        po_lines=po_lines, evidence_issues=validate_extraction_evidence(happy, happy_text))[0]
    duplicate_seed = [{"run_id": "FIXTURE-HAPPY", "vendor": happy.vendor.value,
        "invoice_number": happy.invoice_number.value, "total": happy.total.value,
        "invoice_date": happy.invoice_date.value, "decision": seed_decision,
        "po_number": happy.po_number.value,
        "line_items": [item.model_dump() for item in happy.line_items]}]

    route_failures = []
    for case in expected_cases:
        invoice, text = parsed[case["file"]]
        prior = duplicate_seed if case["file"] in {"possible_duplicate.pdf", "exact_duplicate.pdf"} else []
        extraction_warning = None
        if case["file"] == "photo_blurry_scan.pdf" or case.get("image_only"):
            extraction_warning = "Local fixture preflight does not OCR image-only scans; expected safe route is Review unless another policy exception already requires it."
        actual, checks, _, _ = run_rules(invoice, vendors, pos, prior,
            document_text=text, po_lines=po_lines,
            extraction_warning=extraction_warning,
            evidence_issues=validate_extraction_evidence(invoice, text))
        if actual != case["decision"]:
            failed = [f"{item.rule}: {item.reason}" for item in checks if item.status in {"review", "reject"}]
            route_failures.append(
                f"{case['file']}: label says {case['decision']}, policy returns {actual}; "
                + (" | ".join(failed) or "no non-pass rule reason")
            )
    if route_failures:
        raise ValueError("Fixture decision consistency failed:\n- " + "\n- ".join(route_failures))
    return len(expected_cases)


if __name__ == "__main__":
    count = validate_development_fixtures()
    print(f"Fixture consistency passed: {count} cases match their field labels and policy routes.")
