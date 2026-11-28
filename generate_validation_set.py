"""Create a separate, synthetic, pre-labeled validation corpus (never dev fixtures)."""
import json
import argparse
import re
from pathlib import Path

import fitz

ROOT = Path(__file__).parent


def document(vendor, number, po, bank, line, layout="standard", *, missing=(), note=""):
    code, desc, qty, price, amount = line
    subtotal = qty * price
    tax = round(subtotal * .0825, 2)
    total = round(subtotal + tax, 2)
    date = "2026-11-24"
    if layout == "alternate":
        fields = [f"Supplier Name: {vendor}", f"Invoice ID: {number}", f"Date of Issue: {date}",
                  f"Purchase Order Ref: {po}", "Invoice Currency Code: USD"]
        totals = [f"Net Amount: {subtotal:.2f}", f"VAT: {tax:.2f}", f"Total Payable: {total:.2f}"]
        bankline = f"Remittance Account Ending: {bank}" if bank else ""
    else:
        fields = [f"Vendor: {vendor}", f"Invoice Number: {number}", f"Invoice Date: {date}",
                  f"PO Number: {po}", "Currency: USD"]
        totals = [f"Subtotal: {subtotal:.2f}", f"Tax: {tax:.2f}", f"Total: {total:.2f}"]
        bankline = f"Bank Account Ending: {bank}" if bank else ""
    if "invoice_number" in missing:
        fields = [row for row in fields if not row.startswith(("Invoice Number:", "Invoice ID:"))]
    if "invoice_date" in missing:
        fields = [row for row in fields if not row.startswith(("Invoice Date:", "Date of Issue:"))]
    if "total" in missing:
        totals = [row for row in totals if not row.startswith(("Total:", "Total Payable:"))]
    if "bank_last4" in missing:
        bankline = ""
    if layout == "pipe":
        item_rows = ["SKU | Description | Qty | Unit Price | Amount",
                     f"{code} | {desc} | {qty} | {price:.2f} | {amount:.2f}"]
    elif layout == "whitespace":
        item_rows = ["ITEM DESCRIPTION QUANTITY UNIT PRICE EXTENSION",
                     f"{code}   {desc}   {qty}   {price:.2f}   {amount:.2f}"]
    else:
        item_rows = [f"Line Item: {code} | {desc} | {qty} | {price:.2f} | {amount:.2f}"]
    rows = ["INVOICE", *fields, "Due Date: 2026-12-24", "Payment Terms: NET 30",
            "Bill To: Zamp Labs, Inc.", "Ship To: Receiving Dock", "Service Period: 2026-11-01 through 2026-11-30",
            "Order Reference: Synthetic validation purchase", *item_rows, *totals,
            f"Tax Rate: 8.25%", bankline, note]
    rows = [row for row in rows if row]
    return "\n".join(rows) + "\n", {"vendor": vendor, "invoice_number": number,
        "invoice_date": date if "invoice_date" not in missing else None, "po_number": po,
        "currency": "USD", "total": f"{total:.2f}" if "total" not in missing else None,
        "bank_last4": bank if bank and "bank_last4" not in missing else None,
        "line_items": [{"item_code": code, "description": desc, "quantity": qty,
                        "unit_price": f"{price:.2f}", "amount": f"{amount:.2f}"}]}


def pdf_from_text(text, path, multipage=False, image_only=False):
    doc = fitz.open()
    lines = text.splitlines()
    groups = (lines[:len(lines)//2], lines[len(lines)//2:]) if multipage else (lines,)
    first_vendor = next((re.match(r"\s*(?:Vendor|Supplier Name|Vendor Name)\s*:\s*(.+)", line, re.I)
                         for line in lines if re.match(r"\s*(?:Vendor|Supplier Name|Vendor Name)\s*:", line, re.I)), None)
    vendor_name = first_vendor.group(1).strip() if first_vendor else "Business Supplier"
    vendor_key = vendor_name.casefold()
    themes = (
        ("northstar", (0.08, 0.20, 0.34), (0.13, 0.31, 0.57), (0.93, 0.96, 0.99)),
        ("blue oak", (0.04, 0.34, 0.38), (0.09, 0.48, 0.51), (0.91, 0.97, 0.97)),
        ("harborlight", (0.40, 0.20, 0.11), (0.70, 0.34, 0.15), (0.99, 0.95, 0.90)),
        ("metro paper", (0.17, 0.34, 0.23), (0.29, 0.49, 0.32), (0.93, 0.97, 0.92)),
        ("redwood", (0.38, 0.17, 0.23), (0.62, 0.28, 0.35), (0.98, 0.93, 0.95)),
    )
    navy, blue, pale = next(((dark, accent, tint) for key, dark, accent, tint in themes
                             if key in vendor_key),
                            ((0.08, 0.15, 0.27), (0.13, 0.31, 0.57), (0.94, 0.96, 0.99)))
    ink = (0.13, 0.16, 0.21)
    for group in groups:
        page = doc.new_page(width=612, height=792)
        page.draw_rect(fitz.Rect(0, 0, 612, 82), color=navy, fill=navy)
        initials = "".join(word[0] for word in re.findall(r"[A-Za-z0-9]+", vendor_name)[:3]).upper() or "AP"
        page.draw_circle(fitz.Point(48, 40), 17, color=(1, 1, 1), fill=(1, 1, 1))
        page.insert_text((39, 44), initials, fontsize=8, fontname="hebo", color=navy)
        page.insert_text((76, 38), vendor_name[:42], fontsize=15, fontname="hebo", color=(1, 1, 1))
        page.insert_text((474, 41), "INVOICE" if group is groups[0] else "CONTINUED",
                         fontsize=13, fontname="hebo", color=(1, 1, 1))
        page.insert_text((43, 61), "VENDOR BILLING DOCUMENT  |  FOR ACCOUNTS PAYABLE REVIEW",
                         fontsize=7.5, fontname="helv", color=(0.82, 0.87, 0.94))
        # PyMuPDF uses a top-left origin; increasing y moves down the page.
        # The previous generator started near the bottom and reversed reading order.
        y = 111
        for line in group:
            if not line.strip() or line.strip() == "INVOICE":
                y += 5
                continue
            is_line = line.startswith("Line Item:") or ("|" in line and not line.startswith(("Bill To", "Ship To", "Remit To")))
            is_total = line.startswith(("Subtotal:", "Net Amount:", "Tax:", "VAT:", "GST:", "Total:", "Total Payable:", "Amount Due:"))
            if is_line:
                page.draw_rect(fitz.Rect(36, y - 12, 576, y + 5), color=pale, fill=pale)
            if is_total:
                page.draw_line((36, y - 13), (576, y - 13), color=blue, width=0.55)
            text_line = line[:105]
            if ":" in line:
                label, _, value = line.partition(":")
                page.insert_text((43, y), label + ":", fontsize=8.4,
                                 fontname="hebo", color=blue)
                label_width = fitz.get_text_length(label + ":", fontname="hebo", fontsize=8.4)
                page.insert_text((48 + label_width, y), value.strip()[:82], fontsize=8.4,
                                 fontname="helv", color=ink)
            else:
                page.insert_text((43, y), text_line, fontsize=8.2,
                                 fontname="cour" if "|" in line or line.isupper() else "helv",
                                 color=ink)
            y += 17
            if y > 760:
                break
    if image_only:
        pix = doc[0].get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
        image = fitz.Pixmap(pix, 0) if pix.n >= 4 else pix
        scan = fitz.open()
        page = scan.new_page(width=612, height=792)
        page.insert_image(page.rect, pixmap=image)
        doc.close()
        doc = scan
    doc.save(path)
    doc.close()


def main(output_dir=None, labels_path=None):
    out = Path(output_dir) if output_dir else ROOT / "validation_next_invoices"
    labels_path = Path(labels_path) if labels_path else ROOT / "validation_next_expected.json"
    if not out.is_absolute():
        out = ROOT / out
    if not labels_path.is_absolute():
        labels_path = ROOT / labels_path
    if out.exists() or labels_path.exists():
        raise FileExistsError("Validation set already exists and is frozen. Preserve it; create the next validation set in a new folder with a new labels file.")
    out.mkdir(parents=True)
    cases = []

    def add(case_id, vendor, number, po, bank, line, expected, reason, *, layout="standard",
            missing=(), decision="approve", multipage=False, image_only=False, note=""):
        text, truth = document(vendor, number, po, bank, line, layout, missing=missing, note=note)
        filename = f"{case_id}.pdf"
        pdf_from_text(text, out / filename, multipage=multipage, image_only=image_only)
        truth["line_items"] = truth.pop("line_items")
        cases.append({"file": filename, "decision": decision, "expected_class": expected,
                      "note": reason, "truth": truth, "prior_case_ids": []})

    # Eight clean cases, spanning two approved suppliers and multiple text/table layouts.
    north = "Northstar Office Supply"
    oak = "Blue Oak Technology"
    add("V01", north, "VAL-001", "PO-1001", "1842", ("NS-PPR-10", "Copy paper carton", 2, 82.50, 165.00), "clean", "Supported paper invoice.")
    add("V02", north, "VAL-002", "PO-1001", "1842", ("NS-PEN-02", "Blue pens box", 2, 18.00, 36.00), "clean", "Alternate labels and pipe table.", layout="alternate")
    add("V03", north, "VAL-003", "PO-1001", "1842", ("NS-NBK-01", "Ruled notebooks pack", 3, 12.80, 38.40), "clean", "Whitespace aligned item table.", layout="whitespace")
    add("V04", north, "VAL-004", "PO-1001", "1842", ("NS-INK-04", "Black toner cartridge", 1, 60.00, 60.00), "clean", "Two-page invoice with item detail on page two.", multipage=True)
    add("V05", oak, "VAL-005", "PO-1007", "7301", ("BO-TRN-01", "Cloud course seats", 3, 120.00, 360.00), "clean", "Supported training subscription; service period supplied.")
    add("V06", oak, "VAL-006", "PO-1007", "7301", ("BO-LAB-01", "Lab access seats", 4, 30.00, 120.00), "clean", "Pipe table on software PO.", layout="pipe")
    add("V07", oak, "VAL-007", "PO-1007", "7301", ("BO-TRN-01", "Cloud course seats", 2, 120.00, 240.00), "clean", "Alternate labels on second vendor.", layout="alternate")
    add("V08", north, "VAL-008", "PO-1001", "1842", ("NS-PPR-10", "Copy paper carton", 1, 82.50, 82.50), "clean", "Clean invoice with comma-decimal amount formatting.", layout="comma")

    # Adversarial and exception examples, with expected labels written now, before evaluation.
    add("V09", north, "VAL-001", "PO-1001", "1842", ("NS-PPR-10", "Copy paper carton", 2, 82.50, 165.00), "duplicate", "Exact duplicate of V01.", decision="reject", note="")
    cases[-1]["prior_case_ids"] = ["V01"]
    add("V10", north, "VAL-001-A", "PO-1001", "1842", ("NS-PPR-10", "Copy paper carton", 2, 82.50, 165.00), "duplicate", "Near-duplicate identifier and amount; conservative review.", decision="review")
    cases[-1]["prior_case_ids"] = ["V01"]
    add("V11", north, "VAL-011", "PO-1001", "1842", ("NS-PPR-10", "Copy paper carton", 1, 82.50, 82.50), "missing_field", "Total omitted.", missing=("total",), decision="review")
    add("V12", north, "VAL-012", "PO-1001", "", ("NS-PPR-10", "Copy paper carton", 1, 82.50, 82.50), "missing_field", "Bank suffix omitted.", missing=("bank_last4",), decision="review")
    add("V13", "Northstar Office SuppIy", "VAL-013", "PO-1001", "1842", ("NS-PPR-10", "Copy paper carton", 1, 82.50, 82.50), "lookalike_vendor", "Lookalike supplier spelling requires verification.", decision="review")
    add("V14", north, "VAL-014", "PO-1001", "1842", ("NS-PEN-02", "Blue pens box", 1, 19.00, 19.00), "price_mismatch", "Unit price exceeds PO price tolerance.", decision="review")
    add("V15", north, "VAL-015", "PO-1001", "1842", ("NS-PPR-10", "Copy paper carton", 9, 82.50, 742.50), "quantity_mismatch", "Invoice quantity exceeds received quantity.", decision="review")
    add("V16", "Metro Paper Co", "VAL-016", "PO-1004", "1158", ("MP-LBL-04", "Thermal labels case", 1, 48.00, 48.00), "receipt_problem", "Item is not yet received on the PO.", decision="review")
    add("V17", oak, "VAL-017", "PO-1007", "7301", ("BO-TRN-01", "Cloud course seats", 8, 120.00, 960.00), "split_first", "First installment is within the PO budget.")
    add("V18", oak, "VAL-018", "PO-1007", "7301", ("BO-TRN-01", "Cloud course seats", 6, 120.00, 720.00), "split_overrun", "Second installment exceeds the balance after V17.", decision="review")
    cases[-2]["prior_case_ids"] = []
    cases[-1]["prior_case_ids"] = ["V17"]
    add("V19", north, "VAL-019", "PO-1001", "1842", ("NS-UNKNOWN-99", "Unscheduled product", 1, 25.00, 25.00), "unmatched_code", "Invoice item code is not on the referenced PO.", decision="review")
    add("V20", north, "VAL-020", "PO-1001", "1842", ("NS-PPR-10", "Copy paper carton", 1, 82.50, 82.50), "image_scan", "Image-only document; expected Review in this environment because Tesseract is absent.", decision="review", image_only=True)

    # Apply intentional locale-specific formatting after labels are fixed.
    p = OUT / "V08.pdf"
    src, truth = document(north, "VAL-008", "PO-1001", "1842", ("NS-PPR-10", "Copy paper carton", 1, 82.50, 82.50), "standard")
    src = src.replace("82.50", "82,50").replace("89.31", "89,31")
    pdf_from_text(src, p)
    cases[7]["truth"]["total"] = "89.31"
    # The expected line-item numeric values remain normalized decimals.
    cases[7]["truth"]["line_items"][0]["unit_price"] = "82.50"
    cases[7]["truth"]["line_items"][0]["amount"] = "82.50"

    labels_path.parent.mkdir(parents=True, exist_ok=True)
    labels_path.write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {len(cases)} pre-labeled synthetic validation invoices in {out}")
    print(f"Labels saved to {labels_path}; evaluate only after reviewing and freezing these labels.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default=None, help="New invoice directory; must not already exist")
    parser.add_argument("--labels", default=None, help="New labels JSON path; must not already exist")
    args = parser.parse_args()
    main(args.output_dir, args.labels)
