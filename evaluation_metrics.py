"""Decision metrics that make both unsafe approvals and over-review visible."""


def decision_metrics(rows: list[dict], expected_key="expected", actual_key="actual") -> dict:
    total = len(rows)
    expected_approvals = [row for row in rows if row.get(expected_key) == "approve"]
    expected_non_approvals = [row for row in rows if row.get(expected_key) in {"review", "reject"}]
    predicted_approvals = [row for row in rows if row.get(actual_key) == "approve"]
    true_approvals = [row for row in predicted_approvals if row.get(expected_key) == "approve"]
    false_approvals = [row for row in predicted_approvals if row.get(expected_key) in {"review", "reject"}]
    reviews = [row for row in rows if row.get(actual_key) == "review"]
    return {
        "total_cases": total,
        "expected_approvals": len(expected_approvals),
        "predicted_approvals": len(predicted_approvals),
        "correct_approvals": len(true_approvals),
        "false_approvals": len(false_approvals),
        "false_approval_denominator": len(expected_non_approvals),
        "false_approval_rate": len(false_approvals) / len(expected_non_approvals) if expected_non_approvals else None,
        "approval_precision": len(true_approvals) / len(predicted_approvals) if predicted_approvals else None,
        "approval_recall": len(true_approvals) / len(expected_approvals) if expected_approvals else None,
        "approval_coverage": len(predicted_approvals) / total if total else None,
        "review_count": len(reviews),
        "review_rate": len(reviews) / total if total else None,
    }
