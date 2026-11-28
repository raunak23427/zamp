"""Validate and create realistic, searchable sample invoice PDFs."""

from pathlib import Path

ROOT = Path(__file__).parent
NAVY = (0.08, 0.15, 0.27)
BLUE = (0.13, 0.31, 0.57)
INK = (0.13, 0.16, 0.21)
MUTED = (0.38, 0.42, 0.48)
PALE = (0.94, 0.96, 0.98)
RULE = (0.86, 0.88, 0.91)
KNOWN_LABELS = {
    "Vendor", "Vendor Address", "Vendor Tax ID", "Accounts Payable Contact", "Invoice Number",
    "Invoice Date", "Due Date", "Payment Terms", "PO Number", "Currency", "Bill To",
    "Bill To Address", "Ship To", "Ship To Address", "Service Address", "Service Period",
    "Remit To", "Buyer Contact", "Order Reference", "Tax Rate", "Tax Treatment", "Subtotal",
    "Tax", "Shipping", "Other Charges", "Total", "Bank Account Ending", "Payment Method",
    "Document Type", "Page Count",
}


def pdf_escape(text: str) -> bytes:
    raw = text.encode("ascii", errors="replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def color(rgb):
    return " ".join(f"{part:.3f}" for part in rgb)


def text_op(x, y, size, value, rgb=INK, bold=False):
    font = "/F2" if bold else "/F1"
    return f"BT {font} {size} Tf {color(rgb)} rg {x} {y} Td (".encode() + pdf_escape(str(value)) + b") Tj ET"


def rect_op(x, y, width, height, rgb):
    return f"q {color(rgb)} rg {x} {y} {width} {height} re f Q".encode()


def line_op(x1, y1, x2, y2, rgb=RULE, width=0.7):
    return f"q {color(rgb)} RG {width} w {x1} {y1} m {x2} {y2} l S Q".encode()


def money(value):
    amount = float(value)
    return f"-${abs(amount):,.2f}" if amount < 0 else f"${amount:,.2f}"


def parse_fixture(text):
    fields, items, notes, appendices = {}, [], [], []
    for line in text.splitlines():
        if line.startswith("Line Item:"):
            parts = [part.strip() for part in line.partition(":")[2].split("|")]
            if len(parts) == 5:
                items.append(parts)
        elif line.startswith("Appendix Item:"):
            appendices.append([part.strip() for part in line.partition(":")[2].split("|")])
        elif ":" in line and line.partition(":")[0].strip() in KNOWN_LABELS:
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip()
        elif ":" in line:
            notes.append(line.strip())
        elif line.strip() and line.strip() != "INVOICE":
            notes.append(line.strip())
    return fields, items, notes, appendices


def invoice_pdf(text):
    fields, items, notes, appendices = parse_fixture(text)
    vendor_name = fields.get("Vendor") or fields.get("Supplier Name") or "Business Supplier"
    vendor_key = vendor_name.casefold()
    brand_themes = (
        ("northstar", (0.08, 0.20, 0.34), (0.13, 0.31, 0.57), (0.93, 0.96, 0.99)),
        ("blue oak", (0.04, 0.34, 0.38), (0.09, 0.48, 0.51), (0.91, 0.97, 0.97)),
        ("harborlight", (0.40, 0.20, 0.11), (0.70, 0.34, 0.15), (0.99, 0.95, 0.90)),
        ("metro paper", (0.17, 0.34, 0.23), (0.29, 0.49, 0.32), (0.93, 0.97, 0.92)),
        ("redwood", (0.38, 0.17, 0.23), (0.62, 0.28, 0.35), (0.98, 0.93, 0.95)),
        ("unverified", (0.32, 0.30, 0.31), (0.60, 0.23, 0.20), (0.97, 0.94, 0.93)),
    )
    NAVY, BLUE, PALE = next(((dark, accent, tint) for name, dark, accent, tint in brand_themes
                             if name in vendor_key),
                            ((0.08, 0.15, 0.27), (0.13, 0.31, 0.57), (0.94, 0.96, 0.98)))
    commands = []

    # Brand header
    commands.append(rect_op(0, 734, 612, 58, NAVY))
    title = "CREDIT NOTE" if "CREDIT NOTE" in fields.get("Document Type", "").upper() or "CREDIT NOTE" in text.upper() else "INVOICE"
    commands.append(text_op(40, 757, 22, title, (1, 1, 1), True))
    commands.append(text_op(210, 764, 11, vendor_name, (1, 1, 1), True))
    commands.append(text_op(210, 747, 8, fields.get("Vendor Address", ""), (0.87, 0.90, 0.94)))
    commands.append(text_op(468, 757, 8.5, fields.get("Invoice Number", ""), (1, 1, 1), True))

    # Visible, individually labeled fields keep source evidence clear and extractable.
    metadata = [
        (40, 716, "Vendor", fields.get("Vendor", "")),
        (40, 702, "Vendor Address", fields.get("Vendor Address", "")),
        (40, 688, "Vendor Tax ID", fields.get("Vendor Tax ID", "")),
        (40, 674, "Accounts Payable Contact", fields.get("Accounts Payable Contact", "")),
        (40, 660, "Invoice Number", fields.get("Invoice Number", "")),
        (40, 646, "Invoice Date", fields.get("Invoice Date", "")),
        (40, 632, "Due Date", fields.get("Due Date", "Not stated")),
        (40, 618, "Payment Terms", fields.get("Payment Terms", "Not stated")),
        (40, 604, "PO Number", fields.get("PO Number", "Not stated")),
        (40, 590, "Currency", fields.get("Currency", "USD")),
        (40, 576, "Bill To", fields.get("Bill To", "")),
        (40, 562, "Bill To Address", fields.get("Bill To Address", "")),
        (40, 548, "Ship To", fields.get("Ship To", "")),
        (40, 534, "Ship To Address", fields.get("Ship To Address", "")),
        (40, 520, "Service Address", fields.get("Service Address", "")),
        (40, 506, "Service Period", fields.get("Service Period", "")),
        (40, 492, "Remit To", fields.get("Remit To", "")),
        (40, 478, "Buyer Contact", fields.get("Buyer Contact", "")),
        (40, 464, "Order Reference", fields.get("Order Reference", "")),
        (40, 450, "Tax Rate", fields.get("Tax Rate", "Not stated")),
        (40, 436, "Tax Treatment", fields.get("Tax Treatment", "")),
    ]
    for x, y, label, value in metadata:
        if value:
            commands.append(text_op(x, y, 7.3, f"{label}: {value}", INK))

    # Item table
    table_top = 424
    commands.append(rect_op(40, table_top - 21, 532, 21, BLUE))
    for x, title in [(48, "ITEM"), (126, "DESCRIPTION"), (402, "QTY"), (449, "UNIT PRICE"), (526, "AMOUNT")]:
        commands.append(text_op(x, table_top - 14, 7, title, (1, 1, 1), True))
    row_y = table_top - 42
    for index, (code, description, qty, unit_price, amount) in enumerate(items):
        if index % 2:
            commands.append(rect_op(40, row_y - 8, 532, 28, PALE))
        commands.append(text_op(48, row_y + 2, 7.3, code[:15], INK, True))
        commands.append(text_op(126, row_y + 2, 7.3, description[:48], INK))
        commands.append(text_op(402, row_y + 2, 7.3, qty, INK))
        commands.append(text_op(449, row_y + 2, 7.3, money(unit_price), INK))
        commands.append(text_op(526, row_y + 2, 7.3, money(amount), INK))
        commands.append(line_op(40, row_y - 9, 572, row_y - 9, RULE, 0.4))
        row_y -= 27

    # Totals and remittance instructions
    summary_y = row_y - 11
    commands.append(line_op(370, summary_y + 17, 572, summary_y + 17, BLUE, 1))
    for label, key in [("Subtotal", "Subtotal"), ("Tax", "Tax"), ("Shipping", "Shipping"), ("Other Charges", "Other Charges")]:
        if key in fields:
            commands.append(text_op(390, summary_y, 8, f"{label}:", MUTED))
            commands.append(text_op(512, summary_y, 8, money(fields[key]), INK))
            summary_y -= 15
    commands.append(rect_op(375, summary_y - 33, 197, 25, PALE))
    commands.append(text_op(390, summary_y - 25, 8.5, "Total Due:", NAVY, True))
    if fields.get("Total"):
        commands.append(text_op(500, summary_y - 25, 9, money(fields["Total"]), NAVY, True))
    else:
        commands.append(text_op(500, summary_y - 25, 8, "NOT STATED", NAVY, True))

    footer_y = max(summary_y - 66, 34)
    commands.append(line_op(40, footer_y + 14, 572, footer_y + 14))
    commands.append(text_op(40, footer_y, 7.2, f"Payment: {fields.get('Payment Method', 'See terms')}", MUTED))
    commands.append(text_op(40, footer_y - 12, 7.2, f"Bank account ending: {fields.get('Bank Account Ending', 'not provided')}", MUTED))
    if notes:
        commands.append(text_op(40, footer_y - 24, 7.2, notes[0][:95], MUTED))
    commands.append(text_op(40, 18, 6.5, "Fictional case-study sample | For AP review only | Not a payment instruction", MUTED))
    first_stream = b"\n".join(commands)
    page_count = 2 if fields.get("Page Count") == "2" else 1
    streams = [first_stream]
    if page_count == 2:
        second = [rect_op(0, 734, 612, 58, NAVY), text_op(40, 757, 20, "SUPPORTING DETAIL", (1, 1, 1), True),
                  text_op(405, 757, 8.5, f"Invoice {fields.get('Invoice Number', '')}", (1, 1, 1), True),
                  text_op(40, 708, 11, "Delivery and receiving references", INK, True),
                  rect_op(40, 674, 532, 22, BLUE)]
        for x, label in [(48, "DOCUMENT / REFERENCE"), (265, "DETAIL"), (430, "LOCATION"), (520, "DATE")]:
            second.append(text_op(x, 681, 6.8, label, (1, 1, 1), True))
        y = 646
        for index, appendix in enumerate(appendices):
            padded = appendix + [""] * (4 - len(appendix))
            if index % 2:
                second.append(rect_op(40, y - 8, 532, 28, PALE))
            for x, value, width in [(48, padded[0], 31), (265, padded[1], 25), (430, padded[2], 16), (520, padded[3], 10)]:
                second.append(text_op(x, y + 2, 7.2, value[:width], INK))
            second.append(line_op(40, y - 9, 572, y - 9, RULE, 0.4))
            y -= 29
        second.append(line_op(40, 530, 572, 530))
        second.append(text_op(40, 510, 8, f"Purchase order: {fields.get('PO Number', '')}", MUTED))
        second.append(text_op(40, 495, 8, f"Supplier: {fields.get('Vendor', '')}", MUTED))
        second.append(text_op(40, 18, 6.5, "Fictional case-study sample | Supporting document | Not a payment instruction", MUTED))
        streams.append(b"\n".join(second))

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        (b"<< /Type /Pages /Kids [3 0 R 6 0 R] /Count 2 >>" if page_count == 2 else b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"),
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents " + (b"7 0 R" if page_count == 2 else b"6 0 R") + b" >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>",
    ]
    if page_count == 2:
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 8 0 R >>")
    for stream in streams:
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{number} 0 obj\n".encode())
        output.extend(obj)
        output.extend(b"\nendobj\n")
    xref_offset = len(output)
    output.extend(f"xref\n0 {len(offsets)}\n".encode())
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode())
    return bytes(output)


def main():
    from validate_fixtures import validate_development_fixtures
    from generate_validation_set import pdf_from_text

    count = validate_development_fixtures()
    print(f"Pre-generation fixture consistency passed: {count} cases.")
    for fixture in sorted((ROOT / "sample_invoices").glob("*.txt")):
        if fixture.stem.endswith("_source"):
            continue
        if fixture.stem.startswith(("diverse_", "development_extra_")):
            continue  # These use literal text layouts; invoice_pdf normalizes labels and number formats.
        target = fixture.with_suffix(".pdf")
        target.write_bytes(invoice_pdf(fixture.read_text(encoding="utf-8")))
        print(f"Created {target.name}")
    # The varied parser fixtures intentionally preserve source label order,
    # table layout, and number formatting. The styled renderer normalizes them.
    for fixture in sorted((ROOT / "sample_invoices").glob("diverse_*.txt")):
        pdf_from_text(fixture.read_text(encoding="utf-8"), fixture.with_suffix(".pdf"),
                      multipage=fixture.stem == "diverse_04")
    for fixture in sorted((ROOT / "sample_invoices").glob("development_extra_*.txt")):
        pdf_from_text(fixture.read_text(encoding="utf-8"), fixture.with_suffix(".pdf"))


if __name__ == "__main__":
    main()
