"""Add 20 detailed development invoices across the less-represented vendors."""
import json
from pathlib import Path

import generate_development_expansion as base

ROOT = Path(__file__).parent
SAMPLES = ROOT / "sample_invoices"
EXPECTED = ROOT / "expected.json"

base.VENDORS.update({
    "harborlight": ("Harborlight Logistics", "410 Harbor Exchange, Long Beach, CA 90802", "95-7701842", "invoices@harborlight.example", "PO-1003", "9920"),
    "metro": ("Metro Paper Co", "300 Stationery Lane, Newark, NJ 07102", "22-3907714", "ar@metropaper.example", "PO-1004", "1158"),
    "redwood": ("Redwood Facilities", "7700 Fir Loop, Portland, OR 97204", "93-1168205", "billing@redwoodfacilities.example", "PO-1005", "4406"),
})
base.ITEMS.update({
    "freight": ("HL-LTL-01", "Regional less-than-truckload shipment", 350.00),
    "fuel": ("HL-FUEL-02", "Fuel surcharge per documented route", 100.00),
    "pallet": ("HL-PAL-01", "Pallet handling and dock service", 100.00),
    "labels": ("MP-LBL-04", "Thermal shipping labels, case of 12 rolls", 48.00),
    "folders": ("MP-FLD-02", "Reinforced document folders, carton", 32.00),
    "tape": ("MP-TAP-01", "Tamper-evident packing tape, case", 28.00),
    "hvac": ("RF-HVAC-01", "Preventive HVAC inspection, Oakland site", 1800.00),
    "filters": ("RF-FILT-02", "Air filter replacement allowance", 150.00),
    "report": ("RF-REPORT-01", "Quarterly compliance and service report", 250.00),
})


def main():
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    stems = [f"development_extra_{i:02d}" for i in range(61, 81)]
    if any((SAMPLES / f"{stem}.txt").exists() for stem in stems) or any(
            row.get("file") == f"{stem}.pdf" for stem in stems for row in expected):
        raise FileExistsError("Supplier-diverse development cases already exist; refusing to overwrite them.")

    specs = [
        ("harborlight", [("freight", 2), ("fuel", 2)], "alternate", "review", "PO has an unreconciled opening invoice balance."),
        ("harborlight", [("pallet", 2)], "pipe", "review", "Pallet service has receipt evidence but PO opening quantities are unreconciled."),
        ("harborlight", [("freight", 3), ("pallet", 1)], "whitespace", "review", "Multiple freight lines require opening-balance reconciliation."),
        ("harborlight", [("fuel", 1)], "comma", "review", "Comma-decimal freight surcharge with unreconciled opening PO balance."),
        ("metro", [("labels", 2), ("folders", 1)], "alternate", "review", "Two-item invoice has no receiving record yet."),
        ("metro", [("tape", 2)], "pipe", "review", "Scheduled tape has not been received."),
        ("metro", [("labels", 1), ("tape", 1)], "whitespace", "review", "Mixed packaging items are still pending receipt."),
        ("metro", [("folders", 2)], "comma", "review", "Folder quantity requires receiving confirmation."),
        ("redwood", [("hvac", 1)], "alternate", "review", "HVAC visit has no recorded service receipt."),
        ("redwood", [("filters", 2), ("report", 1)], "pipe", "review", "Maintenance materials and report are pending service completion."),
        ("redwood", [("report", 1)], "whitespace", "review", "Service report line has no completion receipt."),
        ("redwood", [("hvac", 1), ("filters", 1)], "comma", "review", "Mixed maintenance invoice requires service receiving evidence."),
        ("blueoak", [("training", 2), ("lab", 2)], "alternate", "approve", "Fully supported cloud training invoice with service period."),
        ("blueoak", [("training", 3)], "pipe", "approve", "Pipe-table software invoice matches its PO schedule."),
        ("blueoak", [("lab", 4)], "whitespace", "approve", "Whitespace-aligned lab-access invoice matches its PO line."),
        ("blueoak", [("training", 1), ("lab", 3)], "comma", "approve", "Comma-decimal multi-line service invoice."),
        ("blueoak", [("training", 4), ("lab", 4)], "prose", "approve", "Multi-line training invoice with explicit service dates."),
        ("blueoak", [("training", 2)], "standard", "approve", "Clean subscription invoice with all required evidence."),
        ("blueoak", [("lab", 2)], "alternate", "review", "Invoice has an incomplete service-period reference.",),
        ("blueoak", [("training", 1), ("lab", 1)], "pipe", "review", "Invoice is missing its verified bank suffix."),
    ]
    additions = []
    for index, (vendor_key, lines, layout, outcome, note) in enumerate(specs, start=61):
        omitted = ("bank_last4",) if index == 80 else ()
        text, label = base.make_case(index, vendor_key, f"SUP-{index:03d}", lines,
            outcome=outcome, layout=layout, omit=omitted,
            invoice_date="2026-11-25", add_note=note)
        if index == 79:
            # A deliberately absent service period is distinct from a valid subscription.
            text = "\n".join(row for row in text.splitlines() if not row.startswith("Service Period:")) + "\n"
        (SAMPLES / f"development_extra_{index:02d}.txt").write_text(text, encoding="utf-8")
        label["note"] = note
        additions.append(label)
    expected.extend(additions)
    EXPECTED.write_text(json.dumps(expected, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Added {len(additions)} supplier-diverse invoices; development corpus now has {len(expected)} cases.")
    print("Run make_sample_pdfs.py and make_scanned_samples.py to render and create the scan variants.")


if __name__ == "__main__":
    main()
