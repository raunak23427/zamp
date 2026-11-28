"""Generate a separate, deterministic fictional invoice holdout corpus.

These cases are not development fixtures. Do not tune extract.py or rules.py
against this set; use evaluate_holdout.py to report its performance honestly.
"""
from datetime import date, timedelta
import json
from pathlib import Path
import random

import fitz
from PIL import Image, ImageEnhance, ImageFilter
from io import BytesIO

ROOT = Path(__file__).parent
OUT = ROOT / "holdout_invoices"
HOLDOUT_CASE_NUMBERS = (1, 11, 21, 31, 42, 49)
VENDORS = {
    "V001": {"name": "Northstar Office Supply", "address": "1200 Example Drive, Suite 240, Austin, TX 78701", "tax_id": "74-1892040", "email": "ap@northstar.example", "bank": "1842", "po": "PO-1001", "items": [("NS-PPR-10", "Copy paper cartons", 82.50), ("NS-PEN-02", "Blue pen boxes", 18.00), ("NS-NBK-01", "A4 notebook packs", 12.80)]},
    "V002": {"name": "Blue Oak Technology", "address": "85 Cloud Avenue, Suite 500, Denver, CO 80202", "tax_id": "84-5017732", "email": "billing@blueoak.example", "bank": "7301", "po": "PO-1002", "items": [("BO-SEAT-01", "Platform user seats", 165.00), ("BO-STOR-10", "Secure storage allocation", 155.00)]},
    "V003": {"name": "Harborlight Logistics", "address": "410 Harbor Exchange, Long Beach, CA 90802", "tax_id": "95-7701842", "email": "invoices@harborlight.example", "bank": "9920", "po": "PO-1003", "items": [("HL-LTL-01", "Regional freight shipment", 350.00), ("HL-PAL-01", "Dock handling service", 100.00)]},
    "V004": {"name": "Metro Paper Co", "address": "300 Stationery Lane, Newark, NJ 07102", "tax_id": "22-3907714", "email": "ar@metropaper.example", "bank": "1158", "po": "PO-1004", "items": [("MP-LBL-04", "Thermal label cartons", 48.00), ("MP-FLD-02", "Document folder cartons", 32.00)]},
    "V005": {"name": "Redwood Facilities", "address": "7700 Fir Loop, Portland, OR 97204", "tax_id": "93-1168205", "email": "billing@redwoodfacilities.example", "bank": "4406", "po": "PO-1005", "items": [("RF-HVAC-01", "Preventive HVAC inspection visit", 180.00), ("RF-FILT-02", "Air filter replacement set", 75.00)]},
    "V006": {"name": "Unverified Services", "address": "77 Desert Gate, Phoenix, AZ 85004", "tax_id": "86-9015220", "email": "ar@unverified.example", "bank": "0007", "po": "PO-1005", "items": [("UV-SVC-01", "General business service", 125.00), ("UV-SUP-02", "Service supplies", 45.00)]},
}
BUYER = "Zamp Labs, Inc."
BUYER_ADDRESS = "180 Market Street, Floor 8, San Francisco, CA 94105"
RECIPIENTS = {"V001": "2400 Harbor Way, Oakland, CA 94607", "V002": "Digital service; no physical delivery", "V003": "2400 Harbor Way, Oakland, CA 94607", "V004": BUYER_ADDRESS, "V005": "1800 8th Street, Oakland, CA 94607", "V006": BUYER_ADDRESS}


def money(value):
    amount = float(value)
    return f"-${abs(amount):,.2f}" if amount < 0 else f"${amount:,.2f}"


def add_line(page, x, y, value, size=8, bold=False, color=(0.12, 0.16, 0.22)):
    page.insert_text((x, y), str(value), fontname="hebo" if bold else "helv", fontsize=size, color=color)


def calc_items(index, vendor):
    product_a, product_b = vendor["items"][:2]
    qty_a = 1 + (index % 3)
    qty_b = 1 + ((index // 2) % 3)
    # Small deterministic price variations create diverse, reconciled totals.
    price_a = product_a[2]
    price_b = round(product_b[2] + (index % 5) * 1.25, 2)
    rows = [
        {"item_code": product_a[0], "description": product_a[1], "quantity": qty_a, "unit_price": price_a, "amount": round(qty_a * price_a, 2)},
        {"item_code": product_b[0], "description": product_b[1], "quantity": qty_b, "unit_price": price_b, "amount": round(qty_b * price_b, 2)},
    ]
    return rows


def create_pdf(path, facts, style, case_number):
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    page.draw_rect(fitz.Rect(0, 0, 612, 82), color=None, fill=(0.08, 0.15, 0.27))
    title = facts.get("document_type") or ("SUPPLIER BILL" if style == "alt_labels" else "INVOICE")
    add_line(page, 40, 43, title, 22, True, (1, 1, 1))
    add_line(page, 214, 34, facts["vendor"], 11, True, (1, 1, 1))
    add_line(page, 214, 53, facts["vendor_address"], 8, False, (0.9, 0.93, 0.96))
    add_line(page, 488, 43, facts["invoice_number"], 8, True, (1, 1, 1))

    def draw_metadata(target, alt=False, localized=False):
        d = date.fromisoformat(facts["invoice_date"])
        due = date.fromisoformat(facts["due_date"])
        invoice_date = d.strftime("%d/%m/%Y") if localized else d.isoformat()
        due_date = due.strftime("%d/%m/%Y") if localized else due.isoformat()
        if alt:
            fields = [
                ("Supplier Name", facts["vendor"]), ("Supplier location", facts["vendor_address"]),
                ("Tax registration", facts["vendor_tax_id"]), ("Document reference", facts["invoice_number"]),
                ("Issued on", invoice_date), ("Order ref", facts["po_number"]), ("Settlement currency", facts["currency"]),
                ("Customer", BUYER), ("Delivery destination", RECIPIENTS[facts["vendor_id"]]),
                ("Payment due", due_date), ("Terms", "NET 30"),
            ]
        else:
            fields = [
                ("Vendor", facts["vendor"]), ("Vendor Address", facts["vendor_address"]),
                ("Vendor Tax ID", facts["vendor_tax_id"]), ("Accounts Payable Contact", facts["ap_contact"]),
                ("Invoice Number", facts["invoice_number"]), ("Invoice Date", invoice_date),
                ("Due Date", due_date), ("Payment Terms", "NET 30"), ("PO Number", facts["po_number"]),
                ("Currency", facts["currency"]), ("Bill To", BUYER), ("Bill To Address", BUYER_ADDRESS),
                ("Ship To Address", RECIPIENTS[facts["vendor_id"]]), ("Remit To", facts["vendor_address"]),
            ]
            if facts.get("tax_treatment"):
                fields.append(("Tax Treatment", facts["tax_treatment"]))
        fields = [(label, value) for label, value in fields
                  if not (label == "Invoice Number" and facts.get("omit_invoice_number"))
                  and not (label == "PO Number" and facts.get("omit_po_number"))]
        y = 108
        for label, value in fields:
            add_line(target, 42, y, f"{label}: {value}", 7.6)
            y += 14

    if style in {"multi_page", "three_page"}:
        draw_metadata(page)
        add_line(page, 42, 344, "CONTINUED ON PAGE 2 · Item detail and amount due", 9, True, (0.13, 0.31, 0.57))
        total_pages = 3 if style == "three_page" else 2
        add_line(page, 42, 770, f"Purchase reference {facts['case_id']} · Page 1 of {total_pages}", 7)
        page2 = doc.new_page(width=612, height=792)
        page2.draw_rect(fitz.Rect(0, 0, 612, 72), color=None, fill=(0.08, 0.15, 0.27))
        add_line(page2, 40, 43, "INVOICE DETAIL AND TAX SUMMARY", 16, True, (1, 1, 1))
        add_line(page2, 42, 102, f"Invoice {facts['invoice_number']}  |  PO {facts['po_number']}  |  {facts['vendor']}", 9, True)
        draw_table(page2, facts, 143)
        add_line(page2, 42, 770, f"Purchase reference {facts['case_id']} · Page 2 of {total_pages}", 7)
        if style == "three_page":
            page3 = doc.new_page(width=612, height=792)
            page3.draw_rect(fitz.Rect(0, 0, 612, 72), color=None, fill=(0.08, 0.15, 0.27))
            add_line(page3, 40, 43, "DELIVERY AND APPROVAL SUPPORT", 16, True, (1, 1, 1))
            add_line(page3, 42, 112, f"Invoice reference: {facts['invoice_number']}", 9, True)
            add_line(page3, 42, 137, f"Purchase order: {facts['po_number']}", 9)
            add_line(page3, 42, 162, f"Supplier: {facts['vendor']}", 9)
            add_line(page3, 42, 210, "Receiving report: Goods and service quantities reviewed against the delivery record.", 8)
            add_line(page3, 42, 228, "Approver reference: AP-SAMPLE-2026-319 · Approval remains subject to buyer review.", 8)
            add_line(page3, 42, 770, f"Fictional supporting page {facts['case_id']} · Page 3 of 3", 7)
    else:
        draw_metadata(page, alt=style == "alt_labels", localized=style == "localized")
        table_y = 358 if style != "alt_labels" else 290
        draw_table(page, facts, table_y, localized=style == "localized", alt=style == "alt_labels")
        if facts.get("additional_note"):
            add_line(page, 42, 720, facts["additional_note"], 7.2)
        add_line(page, 42, 770, f"Fictional invoice {facts['case_id']} · For AP review only · Not a payment instruction", 6.5, False, (0.38, 0.42, 0.48))

    doc.set_metadata({"title": f"Fictional AP holdout invoice {facts['invoice_number']}", "author": facts["vendor"], "subject": "Synthetic evaluation document; no real bank data"})
    doc.save(path, garbage=4, deflate=True)
    doc.close()


def draw_table(page, facts, start_y, localized=False, alt=False):
    page.draw_rect(fitz.Rect(40, start_y - 17, 572, start_y + 3), color=None, fill=(0.13, 0.31, 0.57))
    for x, label in [(48, "ITEM / SKU"), (173, "DESCRIPTION"), (397, "QTY"), (444, "UNIT PRICE"), (520, "EXTENSION")]:
        add_line(page, x, start_y - 4, label, 6.5, True, (1, 1, 1))
    y = start_y + 12
    for idx, item in enumerate(facts["line_items"]):
        if idx % 2:
            page.draw_rect(fitz.Rect(40, y - 11, 532, 24), color=None, fill=(0.94, 0.96, 0.98))
        if alt:
            line = f"{item['item_code']} | {item['description']} | {item['quantity']} | {item['unit_price']:.2f} | {item['amount']:.2f}"
            add_line(page, 45, y + 3, line, 7)
        else:
            add_line(page, 48, y + 3, item["item_code"], 7, True)
            add_line(page, 173, y + 3, item["description"][:38], 7)
            add_line(page, 397, y + 3, item["quantity"], 7)
            add_line(page, 444, y + 3, amount_text(item["unit_price"], localized), 7)
            add_line(page, 520, y + 3, amount_text(item["amount"], localized), 7)
        page.draw_line((40, y + 10), (572, y + 10), color=(0.86, 0.88, 0.91), width=0.4)
        y += 25
    y += 20
    labels = [("Subtotal", facts["subtotal"]), ("Tax", facts["tax"]), ("Shipping", facts["shipping"]), ("Other Charges", facts["other_charges"]), ("Total Due", facts["total"])]
    for label, value in labels:
        display = amount_text(value, localized)
        if localized:
            label = {"Subtotal": "Net amount", "Tax": "VAT", "Shipping": "Delivery", "Other Charges": "Fees", "Total Due": "Total payable"}[label]
        add_line(page, 384, y, f"{label}: {display}", 8.5, label in {"Total Due", "Total payable"})
        y += 16
    if facts.get("bank_last4"):
        add_line(page, 42, y + 10, f"{facts.get('bank_label', 'Remittance account ending')}: {facts['bank_last4']}", 7.2)
    add_line(page, 42, y + 23, "Please quote the invoice reference when contacting the supplier AP desk.", 7.2)


def amount_text(value, localized=False):
    if localized:
        return f"{float(value):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return money(value)


def flatten_scan(source, target, case_number):
    with fitz.open(source) as doc:
        page = doc[0]
        pix = page.get_pixmap(matrix=fitz.Matrix(1.7, 1.7), alpha=False)
        image = Image.open(BytesIO(pix.tobytes("png"))).convert("RGB")
    image = image.rotate((-1 if case_number % 2 else 1) * (0.5 + case_number % 3 * 0.4), resample=Image.Resampling.BICUBIC, expand=False, fillcolor=(246, 244, 237))
    if case_number % 3 == 0:
        image = image.filter(ImageFilter.GaussianBlur(0.45))
        image = ImageEnhance.Contrast(image).enhance(0.88)
    out = BytesIO()
    image.save(out, format="JPEG", quality=78)
    scan = fitz.open()
    scan.new_page(width=612, height=792).insert_image(fitz.Rect(0, 0, 612, 792), stream=out.getvalue())
    scan.save(target, garbage=4, deflate=True)
    scan.close()


def make_case(number):
    if number == 50:
        vendor_id, po_number = "V006", "PO-1005"
    elif number == 20:
        vendor_id, po_number = "V001", "PO-1006"  # Closed PO.
    else:
        vendor_id = f"V{((number - 1) % 5) + 1:03d}"
        po_number = VENDORS[vendor_id]["po"]
    vendor = VENDORS[vendor_id]
    invoice_number = f"HLD-{number:03d}"
    if number in {1, 2}:
        rows = [
            {"item_code":"NS-PPR-10","description":"Premium copy paper, 10-ream carton","quantity":8,"unit_price":82.50,"amount":660.00},
            {"item_code":"NS-PEN-02","description":"Retractable blue pens, box of 24","quantity":4,"unit_price":18.00,"amount":72.00},
            {"item_code":"NS-NBK-01","description":"A4 ruled notebooks, pack of 5","quantity":10,"unit_price":12.80,"amount":128.00},
            {"item_code":"NS-INK-04","description":"Black laser toner cartridge","quantity":2,"unit_price":60.00,"amount":120.00},
        ]
    else:
        rows = calc_items(number, vendor)
    subtotal = round(sum(row["amount"] for row in rows), 2)
    tax = round(subtotal * 0.0825, 2)
    total = round(subtotal + tax, 2)
    style = "standard"
    if 11 <= number <= 20:
        style = "multi_page"
    elif 21 <= number <= 30:
        style = "alt_labels"
    elif 31 <= number <= 40:
        style = "scan"
    elif 42 <= number <= 47:
        style = "localized"
    if number == 49:
        total = round(total + 17.50, 2)  # Deliberate arithmetic error in the source invoice.
    if number == 47:
        pass  # Currency mismatch is set below.
    bank = "9999" if number == 19 else "" if number == 48 else vendor["bank"]
    currency = "EUR" if number == 47 else "USD"
    if number in {1, 2, 41}:
        invoice_date = date(2026, 11, 10) if number != 2 else date(2026, 11, 11)
    else:
        po_day = {"PO-1001":1,"PO-1002":2,"PO-1003":3,"PO-1004":4,"PO-1005":5,"PO-1006":1,"PO-1007":10,"PO-1008":12,"PO-1009":15,"PO-1010":18}.get(po_number, 1)
        invoice_date = date(2026, 11, max(po_day + 1, 8 + number % 18))
    expected = "approve"
    if number in {2, 8, 13, 19, 20, 47, 48, 49}:
        expected = "review"
    if number == 50:
        expected = "reject"
    facts = {
        "case_id": f"H{number:03d}", "file": f"H{number:03d}_{style}.pdf", "layout": style,
        "expected_decision": expected, "vendor_id": vendor_id, "vendor": vendor["name"],
        "vendor_address": vendor["address"], "vendor_tax_id": vendor["tax_id"], "ap_contact": vendor["email"],
        "invoice_number": invoice_number, "invoice_date": invoice_date.isoformat(),
        "due_date": (invoice_date + timedelta(days=30)).isoformat(), "po_number": po_number,
        "currency": currency, "subtotal": f"{subtotal:.2f}", "tax": f"{tax:.2f}",
        "shipping": "0.00", "other_charges": "0.00", "total": f"{total:.2f}",
        "bank_last4": bank, "line_items": rows,
        "note": note_for(number, style),
    }
    if number == 2:
        facts["prior_case_ids"] = ["H001"]
    return facts


def note_for(number, style):
    if number == 2: return "Same supplier and amount one day after H001; possible duplicate should be reviewed."
    if number in {8, 13}: return "Invoice exceeds the remaining PO balance beyond the configured review tolerance."
    if number == 19: return "Bank suffix differs from the approved vendor record."
    if number == 20: return "Invoice references a closed purchase order."
    if number == 47: return "Currency is EUR while the referenced PO and policy are USD."
    if number == 48: return "Bank suffix is absent; route for verification."
    if number == 49: return "Displayed total is $17.50 higher than subtotal plus tax."
    if number == 50: return "Supplier is present in the master but is on onboarding hold."
    return {"standard":"Ordinary text PDF using conventional invoice labels.","multi_page":"Two-page invoice with header and line totals separated across pages.","alt_labels":"Compact supplier layout with alternate field names and a different table structure.","scan":"Image-only rotated or blurred scan; no selectable text layer.","localized":"Localized date and decimal separators challenge normalization."}[style]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cases = []
    for number in HOLDOUT_CASE_NUMBERS:
        facts = make_case(number)
        target = OUT / facts["file"]
        create_pdf(target, facts, facts["layout"], number)
        if facts["layout"] == "scan":
            flattened = OUT / f".{facts['file']}.text.pdf"
            flatten_scan(target, flattened, number)
            target.write_bytes(flattened.read_bytes())
            flattened.unlink()
        truth = {key:facts[key] for key in ("vendor","invoice_number","invoice_date","due_date","po_number","currency","subtotal","tax","shipping","other_charges","total","bank_last4","line_items")}
        row = {"case_id":facts["case_id"],"file":facts["file"],"layout":facts["layout"],"expected_decision":facts["expected_decision"],"note":facts["note"],"truth":truth}
        if facts.get("prior_case_ids"):
            row["prior_case_ids"] = facts["prior_case_ids"]
        cases.append(row)
    (ROOT / "holdout_expected.json").write_text(json.dumps(cases, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Generated {len(cases)} synthetic holdout invoices in {OUT}")
    print("Expected routes:", {label: sum(c["expected_decision"] == label for c in cases) for label in ("approve","review","reject")})


if __name__ == "__main__":
    main()
