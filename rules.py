from datetime import date
from difflib import SequenceMatcher
import re
import json
from pathlib import Path

from models import InvoiceData, RuleResult

POLICY_PATH = Path(__file__).parent / "config/policy.json"


def load_policy():
    return json.loads(POLICY_PATH.read_text(encoding="utf-8"))


def _value(invoice: InvoiceData, name: str):
    return getattr(invoice, name).value


def _normalize(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").casefold())


def _parsed_date(value):
    try:
        return date.fromisoformat(value or "")
    except ValueError:
        return None


def _line_baseline_is_reconciled(po_number, po, po_lines):
    opening_amount = _number(po.get("amount_invoiced")) or 0.0
    if opening_amount <= 0.0:
        return True
    schedule = [line for line in (po_lines or []) if line.get("po_number", "").casefold() == po_number.casefold()]
    if str(po.get("line_baseline_reconciled", "false")).casefold() != "true" or not schedule:
        return False
    for line in schedule:
        opening_qty = _number(line.get("quantity_invoiced_before_app"))
        ordered = _number(line.get("quantity_ordered"))
        if opening_qty is None or opening_qty < 0 or ordered is None or opening_qty > ordered:
            return False
        line_receiving_setting = (line.get("receiving_required") or "").strip()
        receipt_required = (line_receiving_setting.casefold() == "true" if line_receiving_setting
                            else str(po.get("receiving_required", "false")).casefold() == "true")
        if receipt_required:
            received = _number(line.get("quantity_received"))
            if received is None or opening_qty > received:
                return False
    return True


def run_rules(invoice: InvoiceData, vendors: list[dict], pos: list[dict], prior_runs: list[dict], document_text: str = "",
              po_lines: list[dict] | None = None,
              extraction_warning: str | None = None, evidence_issues: list[dict] | None = None):
    policy = load_policy()
    results: list[RuleResult] = []
    if extraction_warning:
        results.append(RuleResult(rule="document_readability", status="review",
            reason=extraction_warning, evidence={"selectable_or_ocr_text_available": False}))
    if evidence_issues:
        results.append(RuleResult(rule="extraction_evidence", status="review",
            reason="Some extracted values or line items could not be verified against source text; review the quoted evidence before relying on them.",
            evidence={"issues": evidence_issues}))
    elif document_text.strip():
        results.append(RuleResult(rule="extraction_evidence", status="pass",
            reason="Extracted source quotes were found in the document text and support their corresponding values.",
            evidence={"selectable_or_ocr_text_available": True}))
    vendor_name = _value(invoice, "vendor") or ""
    inv_no = (_value(invoice, "invoice_number") or "").strip().casefold()
    required = policy["required_fields"]
    missing = [name for name in required if not _value(invoice, name)]
    confidence_floor = policy["confidence_review_threshold"]
    low_confidence = [name for name in required if _value(invoice, name) and getattr(invoice, name).confidence < confidence_floor]
    completeness_status = "review" if missing or low_confidence else "pass"
    reason_parts = []
    if missing:
        reason_parts.append("Missing critical fields: " + ", ".join(missing))
    if low_confidence:
        reason_parts.append("Low-confidence critical fields: " + ", ".join(low_confidence))
    results.append(RuleResult(rule="completeness", status=completeness_status,
        reason="; ".join(reason_parts) if reason_parts else "All critical fields were extracted with sufficient confidence.", evidence={"missing": missing, "low_confidence": low_confidence, "confidence_threshold": confidence_floor}))

    matches = [v for v in vendors if _normalize(v["legal_name"]) == _normalize(vendor_name)]
    near = [] if matches else [(SequenceMatcher(None, vendor_name.casefold(), v["legal_name"].casefold()).ratio(), v) for v in vendors]
    near = sorted((x for x in near if x[0] >= 0.75), key=lambda item: item[0], reverse=True)
    vendor = matches[0] if matches else None
    if vendor:
        is_approved = vendor["approved"].lower() == "true" and vendor.get("vendor_status", "active").casefold() == "active"
        status = "pass" if is_approved else "reject"
        reason = "Vendor is approved and active." if status == "pass" else "Vendor is present but not approved or not active."
        results.append(RuleResult(rule="vendor", status=status, reason=reason, evidence={"vendor_id": vendor["vendor_id"], "vendor": vendor["legal_name"]}))
    else:
        results.append(RuleResult(rule="vendor", status="review", reason="Vendor was not an exact master-data match; verify identity." if near else "Vendor was not found in the vendor master.", evidence={"submitted_name": vendor_name, "near_matches": [x[1]["legal_name"] for x in near[:2]]}))

    bank = _value(invoice, "bank_last4")
    if vendor and bank:
        bank_confidence = invoice.bank_last4.confidence
        if bank_confidence < confidence_floor:
            bank_status = "review"
            bank_reason = "Bank account suffix was extracted with low confidence; verify it against the vendor master."
        else:
            bank_status = "pass" if bank == vendor["bank_account_last4"] else "review"
            bank_reason = "Bank account ending matches the vendor master." if bank_status == "pass" else "Bank account ending differs from the vendor master; verify out of band."
        results.append(RuleResult(rule="bank", status=bank_status, reason=bank_reason, evidence={"invoice_last4": bank, "master_last4": vendor["bank_account_last4"], "confidence": bank_confidence, "confidence_threshold": confidence_floor}))
    elif vendor:
        results.append(RuleResult(rule="bank", status="review", reason="Bank details are missing from the invoice; verify against the vendor master.", evidence={"master_last4": vendor["bank_account_last4"]}))
    elif bank and not vendor:
        results.append(RuleResult(rule="bank", status="review", reason="Cannot validate bank details without an exact vendor match.", evidence={"invoice_last4": bank}))

    vendor_key, invoice_key = _normalize(vendor_name), _normalize(inv_no)
    exact = [r for r in prior_runs if vendor_key and _normalize(r.get("vendor")) == vendor_key and _normalize(r.get("invoice_number")) == invoice_key and invoice_key]
    results.append(RuleResult(rule="duplicate", status="reject" if exact else "pass", reason="Exact duplicate: same vendor and invoice number appeared in an earlier run." if exact else "No exact duplicate found.", evidence={"earlier_run_id": exact[0].get("run_id") if exact else None}))
    total = _number(_value(invoice, "total"))
    possible = []
    invoice_date = _parsed_date(_value(invoice, "invoice_date"))
    if total is not None:
        for r in prior_runs:
            prior_date = _parsed_date(r.get("invoice_date"))
            date_close = invoice_date and prior_date and abs((invoice_date - prior_date).days) <= policy["tolerances"]["possible_duplicate_date_days"]
            if vendor_key and _normalize(r.get("vendor")) == vendor_key and _number(r.get("total")) == total and date_close:
                possible.append(r)
    if not exact and possible:
        results.append(RuleResult(rule="possible_duplicate", status="review", reason="Same vendor and amount appeared before; this is a review signal, not proof of duplication.", evidence={"earlier_run_id": possible[0].get("run_id"), "amount": total}))

    # Fraud/risk signals prompt review; they never independently establish fraud.
    approval_limit = float(policy["approval_threshold"])
    if total is not None and total > 0:
        near_threshold = approval_limit * 0.99 <= total < approval_limit
        at_or_over_threshold = total >= approval_limit
        round_signal = total >= approval_limit * 0.5 and total < approval_limit and abs(total % 1000) < 0.005
        if near_threshold or round_signal or at_or_over_threshold:
            results.append(RuleResult(rule="approval_threshold_signal", status="review",
                reason="Invoice amount is a round number, close to, or above the configured approval threshold; route for elevated approval and review for threshold avoidance.",
                evidence={"invoice_total": total, "approval_threshold": approval_limit, "near_threshold": near_threshold, "at_or_over_threshold": at_or_over_threshold, "round_amount": round_signal}))

    normalized_document = document_text.casefold()
    if "credit note" in normalized_document or "credit memo" in normalized_document or (total is not None and total < 0):
        results.append(RuleResult(rule="credit_note", status="review",
            reason="Credit notes need credit-specific allocation and matching; this demo routes them to a human reviewer.",
            evidence={"negative_total": total < 0 if total is not None else False}))
    urgent_bank_change = any(term in normalized_document for term in (
        "urgent new account", "urgent bank change", "new bank account", "bank account change",
        "updated bank details", "change our bank", "new account details", "wire to our new",
    ))
    if urgent_bank_change:
        results.append(RuleResult(rule="urgent_bank_change", status="review",
            reason="Invoice text requests an urgent or new payment account. Verify bank changes out of band; invoice instructions are not authoritative.",
            evidence={"signal_terms": [term for term in ("urgent new account", "urgent bank change", "new bank account", "bank account change", "updated bank details", "change our bank", "new account details", "wire to our new") if term in normalized_document]}))

    po_num = _value(invoice, "po_number")
    po = next((p for p in pos if p["po_number"].casefold() == (po_num or "").casefold()), None)
    if not po:
        results.append(RuleResult(rule="purchase_order", status="review", reason="Purchase order was not found.", evidence={"po_number": po_num}))
    elif not vendor:
        results.append(RuleResult(rule="purchase_order", status="review", reason="Cannot validate PO ownership until the invoice vendor is matched exactly.", evidence={"po_number": po_num, "po_vendor_id": po["vendor_id"]}))
    elif vendor and po["vendor_id"] != vendor["vendor_id"]:
        results.append(RuleResult(rule="purchase_order", status="review", reason="Purchase order belongs to a different vendor.", evidence={"po_number": po_num, "po_vendor_id": po["vendor_id"], "vendor_id": vendor["vendor_id"]}))
    elif po["status"].lower() != "open":
        results.append(RuleResult(rule="purchase_order", status="review", reason="Purchase order is not open.", evidence={"po_number": po_num, "status": po["status"]}))
    else:
        prior_po_invoices = [r for r in prior_runs
                             if _normalize(r.get("vendor")) == _normalize(vendor_name)
                             and (r.get("po_number") or "").casefold() == po_num.casefold()
                             and r.get("decision", "review") != "reject"
                             and _normalize(r.get("invoice_number")) != _normalize(inv_no)]
        prior_total = sum(max(0.0, _number(r.get("total")) or 0.0) for r in prior_po_invoices)
        remaining = float(po["amount"]) - float(po["amount_invoiced"]) - prior_total
        opening_amount = float(po.get("amount_invoiced") or 0.0)
        line_baseline_reconciled = _line_baseline_is_reconciled(po_num, po, po_lines)
        if opening_amount > 0 and not line_baseline_reconciled:
            results.append(RuleResult(rule="po_line_baseline", status="review",
                reason="The PO has an opening invoiced balance without item-level quantity allocation; remaining ordered and received quantities cannot be safely confirmed.",
                evidence={"opening_invoiced_amount": opening_amount, "line_baseline_reconciled": False}))
        currency = _value(invoice, "currency") or ""
        if currency != po["currency"]:
            results.append(RuleResult(rule="purchase_order", status="review", reason="Invoice currency does not match PO currency.", evidence={"invoice_currency": currency, "po_currency": po["currency"]}))
        else:
            results.append(RuleResult(rule="purchase_order", status="pass", reason="PO is open and belongs to this vendor.", evidence={"po_number": po_num, "po_amount": float(po["amount"]), "already_invoiced_in_master": float(po["amount_invoiced"]), "prior_invoice_total": round(prior_total, 2), "prior_invoice_count": len(prior_po_invoices), "remaining_balance": round(remaining, 2)}))
            if total is not None:
                if remaining <= 0:
                    results.append(RuleResult(rule="po_balance", status="review", reason="Purchase order has no remaining balance.", evidence={"invoice_total": total, "remaining_balance": remaining}))
                elif total > remaining:
                    overage = (total - remaining) / remaining * 100
                    tolerance = policy["tolerances"]["po_overage_review_percent"]
                    major = policy["tolerances"]["po_overage_major_percent"]
                    status = "pass" if overage <= tolerance else "review"
                    results.append(RuleResult(rule="po_balance", status=status, reason=f"Invoice total ${total:,.2f} is {overage:.2f}% above remaining PO balance ${remaining:,.2f}." + (f" Within the {tolerance:g}% demo tolerance." if status == "pass" else " Requires review.") + (f" Major variance flag (>{major:g}%)." if overage > major else ""), evidence={"invoice_total": total, "remaining_balance": remaining, "overage_percent": round(overage, 2), "major_variance": overage > major}))
                else:
                    results.append(RuleResult(rule="po_balance", status="pass", reason="Invoice fits within the remaining PO balance.", evidence={"invoice_total": total, "remaining_balance": remaining, "unused_balance": round(remaining - total, 2)}))

    # Three-way line checks compare invoice item codes, quantities, and prices
    # to PO schedules and recorded receipts. Historical non-rejected invoices
    # consume both header value and item quantity to prevent split overbilling.
    if po and vendor and po.get("vendor_id") == vendor.get("vendor_id") and po_num:
        schedule = [line for line in (po_lines or []) if line.get("po_number", "").casefold() == po_num.casefold()]
        schedule_by_code = {line.get("item_code", "").strip().casefold(): line for line in schedule}
        service_period_required = any(
            "subscription" in (line.get("category") or "").casefold()
            or "-month" in (line.get("unit") or "").casefold()
            for line in schedule
        )
        prior_po_invoices = [r for r in prior_runs
                             if _normalize(r.get("vendor")) == _normalize(vendor_name)
                             and (r.get("po_number") or "").casefold() == po_num.casefold()
                             and r.get("decision", "review") != "reject"
                             and _normalize(r.get("invoice_number")) != _normalize(inv_no)]
        comparisons = []
        line_issues = []
        opening_amount = float(po.get("amount_invoiced") or 0.0)
        line_baseline_reconciled = _line_baseline_is_reconciled(po_num, po, po_lines)
        opening_quantity_unknown = opening_amount > 0 and not line_baseline_reconciled
        price_tolerance = float(policy["tolerances"].get("po_unit_price_review_percent", 0.0))
        for item in invoice.line_items:
            code = item.item_code.strip().casefold()
            line = schedule_by_code.get(code)
            if not line:
                line_issues.append({"item_code": item.item_code, "issue": "Invoice item code is not present on this PO."})
                comparisons.append({"invoice_item_code": item.item_code, "matched": False})
                continue
            ordered = float(line["quantity_ordered"])
            received_raw = (line.get("quantity_received") or "").strip()
            received_value = _number(received_raw)
            received = max(0.0, received_value) if received_value is not None else 0.0
            po_price = float(line["unit_price"])
            app_prior_qty = sum(float(prior_item.get("quantity") or 0)
                            for prior in prior_po_invoices
                            for prior_item in prior.get("line_items", [])
                            if (prior_item.get("item_code") or "").strip().casefold() == code)
            opening_qty = _number(line.get("quantity_invoiced_before_app"))
            if not opening_quantity_unknown and opening_qty is None:
                opening_qty = 0.0
            prior_qty = (opening_qty or 0.0) + app_prior_qty
            ordered_available = None if opening_quantity_unknown else max(0.0, ordered - prior_qty)
            line_receiving_setting = (line.get("receiving_required") or "").strip()
            receipt_required = (line_receiving_setting.casefold() == "true" if line_receiving_setting
                                else str(po.get("receiving_required", "false")).casefold() == "true")
            receipt_available = max(0.0, received - prior_qty) if receipt_required and not opening_quantity_unknown else None
            price_delta = abs(item.unit_price - po_price) / abs(po_price) * 100 if po_price else (0 if item.unit_price == 0 else 100)
            expected_amount = item.quantity * po_price
            amount_delta = abs(item.amount - expected_amount)
            amount_delta_percent = amount_delta / abs(expected_amount) * 100 if expected_amount else (0 if item.amount == 0 else 100)
            comparison = {
                "invoice_item_code": item.item_code, "po_item_code": line["item_code"],
                "matched": True, "invoice_quantity": item.quantity,
                "ordered_quantity": ordered, "prior_invoiced_quantity": None if opening_quantity_unknown else prior_qty,
                "opening_invoiced_quantity": opening_qty,
                "remaining_ordered_quantity": ordered_available,
                "received_quantity": received if receipt_required else None,
                "received_quantity_recorded": received_value is not None,
                "remaining_received_quantity": receipt_available,
                "receiving_required": receipt_required,
                "invoice_unit_price": item.unit_price, "po_unit_price": po_price,
                "unit_price_variance_percent": round(price_delta, 3),
                "invoice_line_amount": item.amount, "expected_at_po_price": round(expected_amount, 2),
                "line_amount_variance": round(amount_delta, 2),
                "line_amount_variance_percent": round(amount_delta_percent, 3),
                "receipt_reference": line.get("receipt_or_service_reference"),
                "line_status": line.get("line_status"),
            }
            if opening_quantity_unknown:
                line_issues.append({"item_code": item.item_code, "issue": "Opening PO invoices have no item-level quantity allocation; available quantity is unknown.", "comparison": comparison})
            if ordered_available is not None and item.quantity > ordered_available + 1e-9:
                line_issues.append({"item_code": item.item_code, "issue": "Invoice quantity exceeds the remaining ordered quantity.", "comparison": comparison})
            if receipt_required and not opening_quantity_unknown and item.quantity > (receipt_available or 0.0) + 1e-9:
                line_issues.append({"item_code": item.item_code, "issue": "Invoice quantity exceeds the remaining received quantity.", "comparison": comparison})
            if receipt_required and received_value is None:
                line_issues.append({"item_code": item.item_code, "issue": "Receiving is required, but received quantity is missing from the PO line record.", "comparison": comparison})
            if receipt_required and received > 0 and not (line.get("receipt_or_service_reference") or "").strip():
                line_issues.append({"item_code": item.item_code, "issue": "Receiving is required, but the PO line has no receipt reference.", "comparison": comparison})
            if price_delta > price_tolerance + 1e-9:
                line_issues.append({"item_code": item.item_code, "issue": "Invoice unit price exceeds the documented PO price tolerance.", "comparison": comparison})
            if amount_delta_percent > price_tolerance + 1e-9 and amount_delta > 0.02:
                line_issues.append({"item_code": item.item_code, "issue": "Invoice line amount does not agree with quantity at the PO unit price within tolerance.", "comparison": comparison})
            if line.get("line_status", "").casefold() in {"closed", "cancelled", "canceled", "inactive"}:
                line_issues.append({"item_code": item.item_code, "issue": "PO line is not open for invoicing.", "comparison": comparison})
            comparisons.append(comparison)
        if not schedule:
            line_issues.append({"issue": "No PO item schedule is available for this PO."})
        if service_period_required and not _value(invoice, "service_period"):
            line_issues.append({"issue": "A service period is required for subscription or per-month PO lines."})
        if not invoice.line_items:
            line_issues.append({"issue": "Invoice has no extracted line items to compare against the PO."})
        results.append(RuleResult(rule="po_line_match", status="review" if line_issues else "pass",
            reason="PO line items, quantities, prices, and receiving quantities match within policy." if not line_issues else "One or more invoice lines do not match the PO schedule or receiving record; review each comparison.",
            evidence={"po_number": po_num, "receiving_required": any(c.get("receiving_required") for c in comparisons),
                      "service_period_required": service_period_required,
                      "price_tolerance_percent": price_tolerance, "comparisons": comparisons, "issues": line_issues}))

    invoice_day = _parsed_date(_value(invoice, "invoice_date"))
    if _value(invoice, "invoice_date") and not invoice_day:
        results.append(RuleResult(rule="invoice_date", status="review", reason="Invoice date could not be parsed as YYYY-MM-DD.", evidence={"invoice_date": _value(invoice, "invoice_date")}))
    elif invoice_day:
        if invoice_day > date.today():
            results.append(RuleResult(rule="invoice_date", status="review", reason="Invoice date is in the future.", evidence={"invoice_date": invoice_day.isoformat()}))
        elif po and po.get("po_date"):
            po_day = _parsed_date(po["po_date"])
            if po_day and invoice_day < po_day:
                results.append(RuleResult(rule="invoice_date", status="review", reason="Invoice date is earlier than the purchase order date.", evidence={"invoice_date": invoice_day.isoformat(), "po_date": po_day.isoformat()}))

    subtotal, tax = _number(_value(invoice, "subtotal")), _number(_value(invoice, "tax"))
    shipping = _number(_value(invoice, "shipping")) or 0.0
    other_charges = _number(_value(invoice, "other_charges")) or 0.0
    if invoice.line_items:
        extension_differences = [
            {"item_code": item.item_code, "expected": round(item.quantity * item.unit_price, 2), "stated": item.amount}
            for item in invoice.line_items
            if abs(item.quantity * item.unit_price - item.amount) > 0.02
        ]
        item_sum = sum(item.amount for item in invoice.line_items)
        line_sum_difference = round(abs(item_sum - subtotal), 2) if subtotal is not None else None
        line_items_ok = subtotal is not None and not extension_differences and line_sum_difference <= 0.02
        results.append(RuleResult(rule="line_items", status="pass" if line_items_ok else "review",
            reason="Line extensions and item sum reconcile to subtotal." if line_items_ok else "Line items do not reconcile to the stated subtotal; review the itemization.",
            evidence={"item_count": len(invoice.line_items), "line_item_sum": round(item_sum, 2), "subtotal": subtotal, "sum_difference": line_sum_difference, "extension_differences": extension_differences}))
    else:
        results.append(RuleResult(rule="line_items", status="review", reason="No line item detail was extracted; verify the invoice breakdown.", evidence={"item_count": 0}))
    if total is not None and subtotal is not None and tax is not None:
        tax_treatment = (_value(invoice, "tax_treatment") or "").casefold()
        tax_included = "included" in tax_treatment
        calculated_total = subtotal + (0 if tax_included else tax) + shipping + other_charges
        delta = abs(calculated_total - total)
        ok = delta <= policy["tolerances"]["arithmetic_rounding_amount"]
        description = "Tax is marked included; subtotal, shipping, and other charges reconcile to total." if tax_included and ok else "Subtotal, tax, shipping, and other charges reconcile to total." if ok else f"Calculated invoice amount differs from total by ${delta:.2f}."
        results.append(RuleResult(rule="arithmetic", status="pass" if ok else "review", reason=description, evidence={"subtotal": subtotal, "tax": tax, "tax_included": tax_included, "shipping": shipping, "other_charges": other_charges, "calculated_total": round(calculated_total, 2), "total": total, "difference": round(delta, 2)}))
    else:
        results.append(RuleResult(rule="arithmetic", status="review", reason="Cannot verify subtotal + tax = total because a value is missing.", evidence={}))

    currency = _value(invoice, "currency")
    if currency and currency != policy["base_currency"]:
        results.append(RuleResult(rule="currency", status="review", reason="This demo is configured for USD only.", evidence={"currency": currency}))

    statuses = {r.status for r in results}
    decision = "reject" if "reject" in statuses else "review" if "review" in statuses else "approve"
    return decision, results, vendor, po


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
