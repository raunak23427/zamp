"""Evaluate the fresh labeled validation corpus once, without tuning rules."""
import json
import argparse
from pathlib import Path

from evaluation_metrics import decision_metrics
from pipeline import ROOT, run_invoice


def evaluate(invoices_dir=None, labels_file=None, report_file=None):
    invoices_dir = Path(invoices_dir) if invoices_dir else ROOT / "validation_invoices"
    labels_file = Path(labels_file) if labels_file else ROOT / "validation_expected.json"
    out = Path(report_file) if report_file else ROOT / "validation_report.json"
    if not invoices_dir.is_absolute():
        invoices_dir = ROOT / invoices_dir
    if not labels_file.is_absolute():
        labels_file = ROOT / labels_file
    if not out.is_absolute():
        out = ROOT / out
    if out.exists():
        raise FileExistsError("This validation set has already been evaluated and is marked used. Preserve its report; create a new validation set for another final check.")
    labels = json.loads(labels_file.read_text(encoding="utf-8"))
    outputs, runs = [], {}
    field_totals = {}
    item_expected = item_exact = item_extra = 0
    for case in labels:
        path = invoices_dir / case["file"]
        prior = [runs[key] for key in case.get("prior_case_ids", []) if key in runs]
        try:
            result = run_invoice(path.name, path.read_bytes(), prior_runs=prior, extraction_mode="local")
            extracted = result["extracted"]
            actual = result["decision"]
            field_details = {}
            for field, expected in case["truth"].items():
                if field == "line_items":
                    continue
                value = (extracted.get(field) or {}).get("value")
                if field == "total" and value is not None and expected is not None:
                    correct = abs(float(value) - float(expected)) <= 0.001
                else:
                    correct = value == expected
                field_details[field] = {"expected": expected, "actual": value, "correct": correct}
                counts = field_totals.setdefault(field, {"correct": 0, "labeled": 0})
                counts["labeled"] += 1
                counts["correct"] += int(correct)
            expected_items = case["truth"]["line_items"]
            actual_items = extracted.get("line_items") or []
            item_expected += len(expected_items)
            unmatched = list(actual_items)
            case_exact = 0
            for expected_item in expected_items:
                match_index = next((i for i, item in enumerate(unmatched)
                    if item.get("item_code", "").casefold() == expected_item["item_code"].casefold()
                    and item.get("description", "").casefold() == expected_item["description"].casefold()
                    and abs(float(item.get("quantity", -1)) - float(expected_item["quantity"])) < 0.001
                    and abs(float(item.get("unit_price", -1)) - float(expected_item["unit_price"])) < 0.001
                    and abs(float(item.get("amount", -1)) - float(expected_item["amount"])) < 0.001), None)
                if match_index is not None:
                    item_exact += 1
                    case_exact += 1
                    unmatched.pop(match_index)
            item_extra += len(unmatched)
            field_details["line_items"] = {"expected": expected_items, "actual": actual_items,
                "exact_items": case_exact, "expected_item_count": len(expected_items), "extra_items": len(unmatched)}
            runs[case["file"].removesuffix(".pdf")] = {
                "run_id": case["file"], "vendor": result["vendor"], "invoice_number": result["invoice_number"],
                "po_number": extracted.get("po_number", {}).get("value"), "total": result["total"],
                "invoice_date": result["invoice_date"], "decision": result["decision"],
                "line_items": extracted.get("line_items") or []}
            route_reasons = [r["rule"] + ": " + r["reason"] for r in result["rules"] if r["status"] in {"review", "reject"}]
            outputs.append({"file": case["file"], "expected": case["decision"], "actual": actual,
                "expected_class": case["expected_class"], "correct": actual == case["decision"],
                "reason": case["note"], "routing_reasons": route_reasons,
                "field_details": field_details, "line_items_expected": expected_items,
                "line_items_actual": actual_items,
                "line_items_exact_count": case_exact})
        except Exception as exc:
            outputs.append({"file": case["file"], "expected": case["decision"], "actual": "error",
                "expected_class": case["expected_class"], "correct": False,
                "reason": case["note"], "routing_reasons": [str(exc)]})

    metrics = decision_metrics(outputs)
    clean = [row for row in outputs if row["expected_class"] == "clean"]
    clean_approved = sum(row["expected"] == "approve" and row["actual"] == "approve" for row in clean)
    labels3 = ("approve", "review", "reject")
    confusion = {label: {actual: 0 for actual in (*labels3, "error")} for label in labels3}
    for row in outputs:
        expected = row["expected"]
        actual = row["actual"] if row["actual"] in labels3 else "error"
        confusion[expected][actual] += 1
    report = {
        "title": "Fresh synthetic validation set — used after first evaluation",
        "set_size": len(labels), "data_type": "synthetic; small set, not real-world proof",
        "targets_set_before_evaluation": {"false_approvals": 0, "clean_approval_recall_minimum": 0.8},
        "targets_met": {"zero_false_approvals": metrics["false_approvals"] == 0,
                         "clean_approval_recall_at_least_80_percent": clean_approved / len(clean) >= 0.8 if clean else False},
        "false_approvals": metrics["false_approvals"],
        "false_approval_rate": {"false_approvals": metrics["false_approvals"],
                                "expected_non_approvals": metrics["false_approval_denominator"],
                                "rate": metrics["false_approval_rate"]},
        "clean_approval_recall": {"approved": clean_approved, "clean_cases": len(clean),
                                  "rate": clean_approved / len(clean) if clean else None},
        "recall_on_all_expected_approves": {"approved": sum(row["expected"] == "approve" and row["actual"] == "approve" for row in outputs),
            "expected_approve_cases": sum(row["expected"] == "approve" for row in outputs),
            "rate": sum(row["expected"] == "approve" and row["actual"] == "approve" for row in outputs) / max(1, sum(row["expected"] == "approve" for row in outputs))},
        "review_rate": {"reviewed": sum(row["actual"] == "review" for row in outputs),
                        "total": len(outputs), "rate": sum(row["actual"] == "review" for row in outputs) / len(outputs)},
        "decision_accuracy": {"correct": sum(row["correct"] for row in outputs), "total": len(outputs),
                              "rate": sum(row["correct"] for row in outputs) / len(outputs)},
        "confusion_matrix_expected_rows_actual_columns": confusion,
        "critical_field_accuracy": {key: {**value, "accuracy": value["correct"] / value["labeled"] if value["labeled"] else None}
                                    for key, value in field_totals.items()},
        "line_item_accuracy": {"exact_items_matched": item_exact, "expected_items": item_expected,
                               "recall": item_exact / item_expected if item_expected else None,
                               "extra_items": item_extra,
                               "precision": item_exact / (item_exact + item_extra) if item_exact + item_extra else None},
        "case_details": outputs,
        "limitations": ["20 cases: below the preferred 50–100.",
            "All invoices are synthetic and share configured fictional supplier/PO data.",
            "Only one OCR scan case is present; in this environment Tesseract is not installed, so its expected Review is environment-specific.",
            "The 9 clean cases are concentrated in two suppliers and do not establish generalization to real invoices.",
            "The answer key was written before this evaluation; this set is now used and must not be tuned against."],
    }
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--invoices-dir", default=None)
    parser.add_argument("--labels", default=None)
    parser.add_argument("--report", default=None)
    args = parser.parse_args()
    result = evaluate(args.invoices_dir, args.labels, args.report)
    print(json.dumps({key: result[key] for key in ("set_size", "targets_set_before_evaluation", "targets_met",
        "false_approvals", "clean_approval_recall", "review_rate", "decision_accuracy", "confusion_matrix_expected_rows_actual_columns",
        "critical_field_accuracy", "line_item_accuracy")}, indent=2))
