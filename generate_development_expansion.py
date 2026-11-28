"""Append 25 labeled, varied development invoices to the existing 35-case corpus."""
import json
from pathlib import Path

ROOT = Path(__file__).parent
SAMPLES = ROOT / "sample_invoices"
EXPECTED = ROOT / "expected.json"

VENDORS = {
    "northstar": ("Northstar Office Supply", "1200 Example Drive, Austin, TX 78701", "74-1892040", "ap@northstar.example", "PO-1001", "1842"),
    "blueoak": ("Blue Oak Technology", "85 Cloud Avenue, Denver, CO 80202", "84-5017732", "billing@blueoak.example", "PO-1007", "7301"),
}
ITEMS = {
    "paper": ("NS-PPR-10", "Premium copy paper, 10-ream carton", 82.50),
    "pen": ("NS-PEN-02", "Retractable blue pens, box of 24", 18.00),
    "notebook": ("NS-NBK-01", "A4 ruled notebooks, pack of 5", 12.80),
    "toner": ("NS-INK-04", "Black laser toner cartridge", 60.00),
    "training": ("BO-TRN-01", "Secure cloud development course seats", 120.00),
    "lab": ("BO-LAB-01", "Hands-on lab environment access", 30.00),
}


def make_case(index, vendor_key, number, line_specs, *, outcome="approve", layout="labeled",
              invoice_date="2026-11-25", currency="USD", bank=None, vendor_override=None,
              omit=(), add_note="", item_override=None, code_override=None):
    vendor, address, tax_id, email, po, suffix = VENDORS[vendor_key]
    if vendor_override:
        vendor = vendor_override
    lines = []
    for key, quantity in line_specs:
        code, description, price = ITEMS[key]
        if item_override and key in item_override:
            price = item_override[key]
        if code_override and key in code_override:
            code = code_override[key]
        amount = round(price * quantity, 2)
        lines.append({"item_code": code, "description": description, "quantity": quantity,
                      "unit_price": price, "amount": amount})
    subtotal = round(sum(x["amount"] for x in lines), 2)
    tax = round(subtotal * 0.0825, 2)
    total = round(subtotal + tax, 2)
    if "credit" in omit:
        lines = [{**x, "unit_price": -x["unit_price"], "amount": -x["amount"]} for x in lines]
        subtotal, tax, total = -subtotal, -tax, -total
    if layout == "alternate":
        head = [f"Supplier Name: {vendor}", f"Document Reference: {number}",
                f"Issued On: {invoice_date}", f"Purchase Order Ref: {po}", f"Settlement Currency: {currency}"]
        subtotal_line, tax_line, total_line = f"Net Amount: {subtotal:.2f}", f"GST: {tax:.2f}", f"Amount Due: {total:.2f}"
        bank_line = f"Remittance Account Ending: {bank if bank is not None else suffix}"
    else:
        head = [f"Vendor: {vendor}", f"Invoice Number: {number}", f"Invoice Date: {invoice_date}",
                f"PO Number: {po}", f"Currency: {currency}"]
        subtotal_line, tax_line, total_line = f"Subtotal: {subtotal:.2f}", f"Tax: {tax:.2f}", f"Total: {total:.2f}"
        bank_line = f"Bank Account Ending: {bank if bank is not None else suffix}"
    for field, prefix in (("invoice_number", ("Invoice Number:", "Document Reference:")),
                          ("invoice_date", ("Invoice Date:", "Issued On:")),
                          ("po_number", ("PO Number:", "Purchase Order Ref:")),
                          ("total", ("Total:", "Amount Due:")), ("bank_last4", ("Bank Account Ending:", "Remittance Account Ending:"))):
        if field in omit:
            head = [row for row in head if not row.startswith(prefix)]
            if field == "total":
                total_line = ""
            if field == "bank_last4":
                bank_line = ""
    if layout == "pipe":
        item_rows = ["SKU | Description | Qty | Unit Price | Amount"] + [
            f"{x['item_code']} | {x['description']} | {x['quantity']} | {x['unit_price']:.2f} | {x['amount']:.2f}" for x in lines]
    elif layout == "whitespace":
        item_rows = ["ITEM DESCRIPTION QUANTITY UNIT PRICE EXTENSION"] + [
            f"{x['item_code']}    {x['description']}    {x['quantity']}    {x['unit_price']:.2f}    {x['amount']:.2f}" for x in lines]
    elif layout == "prose":
        item_rows = [f"Line Item: {x['item_code']} | {x['description']} | {x['quantity']} | {x['unit_price']:.2f} | {x['amount']:.2f}" for x in lines]
    else:
        item_rows = [f"Line Item: {x['item_code']} | {x['description']} | {x['quantity']} | {x['unit_price']:.2f} | {x['amount']:.2f}" for x in lines]
    if "line_items" in omit:
        item_rows = []
    if layout in {"pipe", "whitespace"}:
        if "line_items" in omit:
            item_rows = []
    service_period = "Service Period: 2026-11-01 through 2026-11-30" if vendor_key == "blueoak" else ""
    order_ref = "Order Reference: Cost center OPS-410; site and receiving reference OPS-RCV-2026-11"
    # The regression case deliberately places an unrelated order reference before the explicit PO.
    fields = head
    if index == 3:
        fields.insert(0, "Order Reference: Facilities renewal, cost center OPS-410")
    rows = ["INVOICE", *fields, f"Vendor Address: {address}", f"Vendor Tax ID: {tax_id}",
            f"Accounts Payable Contact: {email}", "Due Date: 2026-12-24", "Payment Terms: NET 30",
            "Bill To: Zamp Labs, Inc.", "Bill To Address: 180 Market Street, San Francisco, CA 94105",
            "Ship To: Oakland Receiving, 2400 Harbor Way", service_period, order_ref,
            "Packing Slip / Service Ticket: OPS-RCV-2026-11", *item_rows,
            subtotal_line, tax_line, "Tax Rate: 8.25%", total_line, bank_line,
            "Remit To: Supplier remittance address on approved vendor record",
            "Payment Method: ACH only to verified vendor master", add_note]
    rows = [x for x in rows if x]
    if layout == "pipe" or layout == "whitespace":
        rows.insert(rows.index(next(x for x in rows if x.startswith("Subtotal:") or x.startswith("Net Amount:"))), "")
    if layout == "comma":
        rows = [x.replace(".00", ",00").replace(".50", ",50").replace(".80", ",80") for x in rows]
    text = "\n".join(rows) + "\n"
    truth = {"vendor": vendor, "invoice_number": None if "invoice_number" in omit else number,
             "invoice_date": None if "invoice_date" in omit else invoice_date,
             "po_number": None if "po_number" in omit else po, "currency": currency,
             "subtotal": f"{subtotal:.2f}", "tax": f"{tax:.2f}",
             "total": None if "total" in omit else f"{total:.2f}",
             "bank_last4": None if "bank_last4" in omit else (bank if bank is not None else suffix),
             "line_item_count": len(lines) if "line_items" not in omit else 0}
    note = {
        "approve": "Fully supported invoice matches vendor, PO lines, quantities, arithmetic, and currency.",
        "review": "A deliberate extraction, vendor, PO, currency, arithmetic, or receiving exception needs human review.",
        "reject": "Supplier is configured as unapproved and should be rejected.",
    }[outcome]
    if index == 3:
        note = "Regression: unrelated Order Reference precedes the explicit PO number."
    label = {"file": f"development_extra_{index:02d}.pdf", "decision": outcome,
             "note": note, "truth": truth}
    return text, label


def main():
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    additions = []
    if any((SAMPLES / f"development_extra_{i:02d}.txt").exists() for i in range(1, 26)):
        raise FileExistsError("Development expansion source files already exist; refusing to overwrite them.")

    specs = [
        ("northstar", [("paper", 1)], "prose"), ("blueoak", [("training", 2)], "alternate"),
        ("northstar", [("pen", 2)], "pipe"), ("northstar", [("notebook", 2)], "whitespace"),
        ("blueoak", [("lab", 3)], "pipe"), ("northstar", [("toner", 1)], "standard"),
        ("northstar", [("paper", 8)], "standard"), ("blueoak", [("training", 4)], "standard"),
        ("northstar", [("paper", 1), ("pen", 1)], "pipe"), ("blueoak", [("training", 2), ("lab", 3)], "whitespace"),
        ("northstar", [("paper", 1)], "alternate"), ("northstar", [("pen", 1)], "standard"),
        ("blueoak", [("training", 1)], "alternate"), ("northstar", [("notebook", 1)], "comma"),
        ("northstar", [("paper", 1)], "standard"), ("northstar", [("pen", 1)], "standard"),
        ("northstar", [("paper", 9)], "standard"), ("northstar", [("paper", 1)], "standard"),
        ("northstar", [("paper", 1)], "standard"), ("northstar", [("paper", 1)], "alternate"),
        ("northstar", [("paper", 1)], "standard"), ("northstar", [("paper", 1)], "standard"),
        ("northstar", [("paper", 9)], "standard"), ("northstar", [("paper", 1)], "standard"),
        ("northstar", [("paper", 1)], "standard"),
    ]
    for i, (vendor_key, line_specs, layout) in enumerate(specs, start=1):
        outcome, omit, overrides, date, currency, bank, vendor_override, note = "approve", (), {}, "2026-11-25", "USD", None, None, ""
        image_mode = None
        if i == 11: outcome, omit = "review", ("total",)
        elif i == 12: outcome, omit = "review", ("bank_last4",)
        elif i == 13: outcome, omit = "review", ("po_number",)
        elif i == 14: outcome, bank = "review", "7777"
        elif i == 15: outcome, currency = "review", "EUR"
        elif i == 16: outcome, overrides = "review", {"pen": 19.00}
        elif i == 17: outcome = "review" # quantity 9 exceeds received 8 for paper
        elif i == 18: outcome = "review"
        elif i == 19: outcome, omit = "review", ("line_items",)
        elif i == 20: outcome, date = "review", "2027-01-15"
        elif i == 21: outcome, vendor_override = "review", "Northstar Office SuppIy"
        elif i == 22: outcome, omit, image_mode = "review", ("bank_last4",), "color"
        elif i == 23: outcome, currency, image_mode = "review", "CAD", "cool"
        elif i == 24: outcome, image_mode = "review", "bw"
        elif i == 25: outcome, omit, image_mode = "review", ("total",), "blur"
        text, label = make_case(i, vendor_key, f"DX-{i:03d}", line_specs, outcome=outcome,
                                layout=layout, invoice_date=date, currency=currency,
                                bank=bank, vendor_override=vendor_override, omit=omit,
                                add_note=note, item_override=overrides,
                                code_override={"paper": "NS-UNKNOWN-99"} if i == 18 else None)
        if image_mode:
            label["image_only"] = True
            label["scan_style"] = image_mode
        (SAMPLES / f"development_extra_{i:02d}.txt").write_text(text, encoding="utf-8")
        additions.append(label)
    expected.extend(additions)
    EXPECTED.write_text(json.dumps(expected, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Added {len(additions)} detailed development fixtures; corpus now has {len(expected)} labeled cases.")
    print("PDFs and scan variants are generated by make_sample_pdfs.py and make_scanned_samples.py.")


if __name__ == "__main__":
    main()
