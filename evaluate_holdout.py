"""Evaluate the separate holdout set without adding it to live invoice history."""
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import platform
import shutil

from pipeline import ROOT, run_invoice
from evaluation_metrics import decision_metrics


def field_value(extracted, key):
    if key == "line_items":
        return [{name: item.get(name) for name in ("item_code", "description", "quantity", "unit_price", "amount")}
                for item in (extracted.get("line_items") or [])]
    entry = extracted.get(key) or {}
    return entry.get("value")


def same_value(expected, actual, key):
    numeric = {"subtotal", "tax", "shipping", "other_charges", "total", "quantity", "unit_price", "amount"}
    if key in numeric:
        if expected is None or actual is None:
            return expected is actual
        try:
            return Decimal(str(expected).replace(",", "")) == Decimal(str(actual).replace(",", ""))
        except InvalidOperation:
            return False
    if key == "line_items":
        if len(expected) != len(actual):
            return False
        return all(all(same_value(exp.get(k), got.get(k), k) for k in ("item_code", "description", "quantity", "unit_price", "amount"))
                   for exp, got in zip(expected, actual))
    return expected == actual


def evaluate():
    cases = json.loads((ROOT / "holdout_expected.json").read_text(encoding="utf-8"))
    reference_path = ROOT / "reference_expected.json"
    if reference_path.exists():
        cases.extend(json.loads(reference_path.read_text(encoding="utf-8")))
    by_id = {}
    rows = []
    for case in cases:
        path = ROOT / case.get("directory", "holdout_invoices") / case["file"]
        prior = [by_id[case_id] for case_id in case.get("prior_case_ids", []) if case_id in by_id]
        try:
            run = run_invoice(path.name, path.read_bytes(), prior_runs=prior, extraction_mode="local")
            extracted = run["extracted"]
            fields = {}
            for key, expected in case["truth"].items():
                actual = field_value(extracted, key)
                fields[key] = {"expected": expected, "actual": actual, "correct": same_value(expected, actual, key)}
            row = {
                "case_id": case["case_id"], "file": case["file"], "layout": case["layout"],
                "expected": case["expected_decision"], "actual": run["decision"],
                "decision_correct": run["decision"] == case["expected_decision"],
                "false_approval": case["expected_decision"] != "approve" and run["decision"] == "approve",
                "note": case["note"], "fields": fields,
                "review_reasons": [r["reason"] for r in run["rules"] if r["status"] in {"review", "reject"}],
                "error": None,
            }
            by_id[case["case_id"]] = {"run_id": run["run_id"], "vendor": run["vendor"],
                                      "invoice_number": run["invoice_number"], "po_number": extracted["po_number"]["value"],
                                      "total": run["total"], "invoice_date": run["invoice_date"],
                                      "decision": run["decision"], "line_items": extracted.get("line_items") or []}
        except Exception as exc:
            row = {"case_id": case["case_id"], "file": case["file"], "layout": case["layout"],
                   "expected": case["expected_decision"], "actual": "error", "decision_correct": False,
                   "false_approval": False, "note": case["note"], "fields": {},
                   "review_reasons": [], "error": str(exc)}
        rows.append(row)

    decision_correct = sum(row["decision_correct"] for row in rows)
    false_approvals = sum(row["false_approval"] for row in rows)
    field_cells = [cell for row in rows for cell in row["fields"].values()]
    field_correct = sum(cell["correct"] for cell in field_cells)
    line_item_cells = []
    line_item_count_correct = 0
    line_item_count_total = 0
    for row in rows:
        if "line_items" not in row["fields"]:
            continue
        expected_items = row["fields"]["line_items"]["expected"] or []
        actual_items = row["fields"]["line_items"]["actual"] or []
        line_item_count_total += 1
        line_item_count_correct += len(expected_items) == len(actual_items)
        for index in range(max(len(expected_items), len(actual_items))):
            for key in ("item_code", "description", "quantity", "unit_price", "amount"):
                if index >= len(expected_items) or index >= len(actual_items):
                    line_item_cells.append(False)
                else:
                    line_item_cells.append(same_value(expected_items[index].get(key), actual_items[index].get(key), key))
    matrix = {label: {actual: 0 for actual in ("approve", "review", "reject", "error")} for label in ("approve", "review", "reject")}
    for row in rows:
        matrix[row["expected"]][row["actual"] if row["actual"] in {"approve", "review", "reject"} else "error"] += 1
    decision_quality = decision_metrics(rows)
    report = {
        "purpose": "Synthetic holdout evaluation; do not tune extraction or rules against these cases.",
        "extraction_mode": "local",
        "environment": {"python": platform.python_version(), "tesseract_available": bool(shutil.which("tesseract"))},
        "total_cases": len(rows),
        "decision_correct": decision_correct,
        "decision_accuracy": round(decision_correct / len(rows), 4) if rows else None,
        "false_approvals": false_approvals,
        "false_approval_rate_on_nonapprove_cases": round(false_approvals / max(1, sum(r["expected"] != "approve" for r in rows)), 4),
        "false_approval_cases": [
            {"case_id": row["case_id"], "file": row["file"], "expected": row["expected"], "actual": row["actual"]}
            for row in rows if row["false_approval"]
        ],
        "decision_quality": decision_quality,
        "field_correct": field_correct,
        "field_total": len(field_cells),
        "field_accuracy": round(field_correct / len(field_cells), 4) if field_cells else None,
        "line_item_count_correct": line_item_count_correct,
        "line_item_count_total": line_item_count_total,
        "line_item_fields_correct": sum(line_item_cells),
        "line_item_fields_total": len(line_item_cells),
        "line_item_field_accuracy": round(sum(line_item_cells) / len(line_item_cells), 4) if line_item_cells else None,
        "confusion_matrix": matrix,
        "by_layout": {},
        "cases": rows,
    }
    for layout in sorted({r["layout"] for r in rows}):
        subset = [r for r in rows if r["layout"] == layout]
        report["by_layout"][layout] = {
            "cases": len(subset), "decisions_correct": sum(r["decision_correct"] for r in subset),
            "false_approvals": sum(r["false_approval"] for r in subset),
        }
    (ROOT / "holdout_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Holdout cases: {report['total_cases']}")
    print(f"Decision accuracy: {decision_correct}/{len(rows)} ({report['decision_accuracy']:.1%})")
    print(f"Field accuracy: {field_correct}/{len(field_cells)} ({report['field_accuracy']:.1%})")
    print(f"Line-item field accuracy: {sum(line_item_cells)}/{len(line_item_cells)} ({report['line_item_field_accuracy']:.1%})")
    print(f"False approvals: {false_approvals}")
    print(f"Approval coverage: {decision_quality['predicted_approvals']}/{len(rows)} ({decision_quality['approval_coverage']:.1%})")
    print(f"Approval recall: {decision_quality['correct_approvals']}/{decision_quality['expected_approvals']} ({decision_quality['approval_recall']:.1%})")
    print("By layout:")
    for layout, values in report["by_layout"].items():
        print(f"  {layout}: {values['decisions_correct']}/{values['cases']} decisions, {values['false_approvals']} false approvals")
    print("Report saved to holdout_report.json")
    return report


if __name__ == "__main__":
    evaluate()
