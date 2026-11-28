"""Add ten policy-labeled development invoices with varied text/layout cases."""
import json
from pathlib import Path

ROOT = Path(__file__).parent
SAMPLES = ROOT / "sample_invoices"
EXPECTED = ROOT / "expected.json"
BASE = (SAMPLES / "happy_path.txt").read_text(encoding="utf-8")


def replace_lines(text, replacements):
    lines = text.splitlines()
    out = []
    for line in lines:
        key = line.partition(":")[0]
        if key in replacements:
            replacement = replacements[key]
            if replacement is not None:
                out.append(f"{key}: {replacement}")
            replacements[key] = None
        else:
            out.append(line)
    for key, value in replacements.items():
        if value is not None:
            out.append(f"{key}: {value}")
    return "\n".join(out) + "\n"


def base_case(number, date="2026-11-25"):
    text = BASE.replace("NS-204", number).replace("2026-11-20", date)
    return text


def write_case(stem, text, decision, note, truth):
    (SAMPLES / f"{stem}.txt").write_text(text, encoding="utf-8")
    return {"file": f"{stem}.pdf", "decision": decision, "note": note, "truth": truth}


def main():
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    stems = [f"diverse_{n:02d}" for n in range(1, 11)]
    if any((SAMPLES / f"{stem}.txt").exists() for stem in stems) or any(row["file"] == f"{stem}.pdf" for stem in stems for row in expected):
        raise FileExistsError("Diverse development fixtures already exist; refusing to overwrite labeled examples.")
    cases = []

    # 1. Label-order collision: an order reference occurs before the true PO.
    text = base_case("DV-001")
    rows = text.splitlines()
    ref = next(row for row in rows if row.startswith("Order Reference:"))
    po = next(row for row in rows if row.startswith("PO Number:"))
    rows.remove(ref)
    rows.insert(rows.index(po), ref)
    # Keep the order reference before the single explicit PO label.
    cases.append(write_case(stems[0], "\n".join(rows) + "\n", "approve",
        "Clean invoice; prose order reference precedes explicit PO label.",
        {"vendor":"Northstar Office Supply","invoice_number":"DV-001","invoice_date":"2026-11-25","po_number":"PO-1001","currency":"USD","subtotal":"980.00","tax":"80.85","total":"1060.85","bank_last4":"1842","line_item_count":4}))

    # 2. Alternative header labels and comma-decimal amounts with pipe table.
    text = """INVOICE
Supplier Name: Northstar Office Supply
Invoice ID: DV-002
Date of Issue: 2026-11-25
Purchase Order Ref: PO-1001
Invoice Currency Code: USD
Remittance Account Ending: 1842
SKU | Description | Qty | Unit Price | Amount
NS-PPR-10 | Copy paper carton | 1 | 82,50 | 82,50
Net Amount: 82,50
VAT: 6,81
Total Payable: 89,31
"""
    cases.append(write_case(stems[1], text, "approve", "Alternate labels, pipe table, and decimal-comma amounts.",
        {"vendor":"Northstar Office Supply","invoice_number":"DV-002","invoice_date":"2026-11-25","po_number":"PO-1001","currency":"USD","subtotal":"82.50","tax":"6.81","total":"89.31","bank_last4":"1842","line_item_count":1}))

    # 3. Monospaced whitespace table and alternate service supplier.
    text = """INVOICE
Vendor: Blue Oak Technology
Invoice Number: DV-003
Invoice Date: 2026-11-25
PO Number: PO-1007
Currency: USD
Service Period: 2026-11-01 through 2026-11-30
Bank Account Ending: 7301
ITEM DESCRIPTION QUANTITY UNIT PRICE EXTENSION
BO-TRN-01 Secure cloud development course seats 2 120,00 240,00
Subtotal: 240,00
Tax: 19,80
Total: 259,80
"""
    cases.append(write_case(stems[2], text, "approve", "Second approved supplier with whitespace-aligned service table.",
        {"vendor":"Blue Oak Technology","invoice_number":"DV-003","invoice_date":"2026-11-25","po_number":"PO-1007","currency":"USD","subtotal":"240.00","tax":"19.80","total":"259.80","bank_last4":"7301","line_item_count":1}))

    # 4. Two-page invoice with the item schedule continuing after the header.
    text = base_case("DV-004")
    text = "Page Count: 2\n" + text
    cases.append(write_case(stems[3], text, "approve", "Two-page invoice; full item table is read across pages.",
        {"vendor":"Northstar Office Supply","invoice_number":"DV-004","invoice_date":"2026-11-25","po_number":"PO-1001","currency":"USD","subtotal":"980.00","tax":"80.85","total":"1060.85","bank_last4":"1842","line_item_count":4}))

    # 5. PO unit-price mismatch beyond configured tolerance; arithmetic remains valid.
    text = base_case("DV-005").replace("| 4 | 18.00 | 72.00", "| 4 | 19.00 | 76.00")
    text = replace_lines(text, {"Subtotal":"984.00","Tax":"81.18","Total":"1065.18"})
    cases.append(write_case(stems[4], text, "review", "Pen unit price exceeds PO tolerance although invoice arithmetic reconciles.",
        {"vendor":"Northstar Office Supply","invoice_number":"DV-005","invoice_date":"2026-11-25","po_number":"PO-1001","currency":"USD","subtotal":"984.00","tax":"81.18","total":"1065.18","bank_last4":"1842","line_item_count":4}))

    # 6. Quantity exceeds the received quantity for the paper line.
    text = base_case("DV-006").replace("| 8 | 82.50 | 660.00", "| 9 | 82.50 | 742.50")
    text = replace_lines(text, {"Subtotal":"1062.50","Tax":"87.66","Total":"1150.16"})
    cases.append(write_case(stems[5], text, "review", "Invoice quantity is higher than the receipt quantity.",
        {"vendor":"Northstar Office Supply","invoice_number":"DV-006","invoice_date":"2026-11-25","po_number":"PO-1001","currency":"USD","subtotal":"1062.50","tax":"87.66","total":"1150.16","bank_last4":"1842","line_item_count":4}))

    # 7. Required remittance suffix omitted.
    text = "\n".join(row for row in base_case("DV-007").splitlines() if not row.startswith("Bank Account Ending:")) + "\n"
    cases.append(write_case(stems[6], text, "review", "Bank suffix is absent; vendor payment details cannot be confirmed.",
        {"vendor":"Northstar Office Supply","invoice_number":"DV-007","invoice_date":"2026-11-25","po_number":"PO-1001","currency":"USD","subtotal":"980.00","tax":"80.85","total":"1060.85","bank_last4":None,"line_item_count":4}))

    # 8. Lookalike supplier name.
    text = base_case("DV-008").replace("Vendor: Northstar Office Supply", "Vendor: Northstar Office SuppIy")
    cases.append(write_case(stems[7], text, "review", "Lookalike supplier spelling needs identity review.",
        {"vendor":"Northstar Office SuppIy","invoice_number":"DV-008","invoice_date":"2026-11-25","po_number":"PO-1001","currency":"USD","subtotal":"980.00","tax":"80.85","total":"1060.85","bank_last4":"1842","line_item_count":4}))

    # 9. Missing invoice number.
    text = "\n".join(row for row in base_case("DV-009").splitlines() if not row.startswith("Invoice Number:")) + "\n"
    cases.append(write_case(stems[8], text, "review", "Invoice number is absent, so duplicate control cannot run safely.",
        {"vendor":"Northstar Office Supply","invoice_number":None,"invoice_date":"2026-11-25","po_number":"PO-1001","currency":"USD","subtotal":"980.00","tax":"80.85","total":"1060.85","bank_last4":"1842","line_item_count":4}))

    # 10. Foreign currency against a USD PO.
    text = base_case("DV-010").replace("Currency: USD", "Currency: EUR")
    cases.append(write_case(stems[9], text, "review", "Invoice currency differs from the configured USD purchase order.",
        {"vendor":"Northstar Office Supply","invoice_number":"DV-010","invoice_date":"2026-11-25","po_number":"PO-1001","currency":"EUR","subtotal":"980.00","tax":"80.85","total":"1060.85","bank_last4":"1842","line_item_count":4}))

    expected.extend(cases)
    EXPECTED.write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")
    print(f"Added {len(cases)} labeled development cases; total is now {len(expected)}.")


if __name__ == "__main__":
    main()
