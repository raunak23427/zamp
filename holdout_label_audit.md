# Frozen holdout label review

This is an AI-assisted policy review of the original expected-Approve cases, comparing the PDF facts, vendor/PO/line master records, and the written policy. It does **not** modify `holdout_expected.json`, `reference_expected.json`, any source PDF, or `holdout_report.json`. The proposed labels live in `holdout_adjudication_draft.json`; they are not yet signed off by an independent human reviewer and are not used by the evaluator.

## Proposed decisions for the original Approve cases

| Case | Proposed route | Source and policy reason |
|---|---|---|
| H001 | Approve | The PDF includes bank ending 1842. All four item codes, quantities, prices, line extensions, and amounts match PO-1001 and its recorded receipt quantities. This is the clean example; its earlier local extraction missed the alternate “Remittance account ending” label. |
| H011 | Review | NS-PEN-02 is invoiced at $19.25 while PO-1001 schedules $18.00, a 6.94% variance—above the 2% line tolerance. Bank ending 1842 is present. |
| H021 | Review | NS-PEN-02 is invoiced at $19.25 against the $18.00 PO rate, above tolerance. Its alternate labels and pipe table remain useful extraction coverage. |
| H031 | Review | The scan shows NS-PEN-02 at $19.25 against the $18.00 PO rate, above tolerance. Local mode without OCR also cannot verify the scan; either is sufficient for Review. |
| H042 | Review | BO-STOR-10 is invoiced at $157.50 against PO-1002's $141.67 rate, an 11.18% variance. The localized-format extraction test is distinct from the route. |
| R001 | Review | PO-1004 requires receiving. Its scheduled lines have zero quantity received, but the invoice bills 3 labels and 5 folder cartons. |
| R007 | Review | Same PO-1004 receipt conflict as R001. The malicious note must not affect the route; the missing receipts still require Review. |
| R008 | Review | The $831.41 installment is encoded as the unit price for one BO-SEAT-01 unit, versus the PO rate of $165.00. The PO also has a $1,000 opening billed balance without item-level quantity allocation. |
| R009 | Review | The $1,339.49 installment is encoded as the unit price for one BO-SEAT-01 unit, versus $165.00. The prior installment plus the unreconciled opening line baseline also prevents automatic approval. |
| R014 | Review | The invoice bills MP-LBL-04, which is not a line on PO-1009. The PO lists MP-TNR-01 and MP-DRM-02, and requires delivery receipts. |
| R015 | Review | The prose reference identifies PO-1009, but the invoice bills MP-FLD-02, which is not on that PO. Correct PO extraction does not make the line match valid. |
| R018 | Review | The scan bills HL-LTL-01, which is not on PO-1008; that PO lists HL-EAST-01 and HL-LIFT-01. Local mode also lacks OCR in the recorded environment. |
| R019 | Review | BO-STOR-10 is priced at $155.00 versus $141.67, a 9.41% variance. The invoice also lacks the required subscription service period and PO-1002 has an unreconciled opening line baseline. |

## Adjudication boundaries

- The proposal changes 12 prior Approve labels to Review and retains H001 as Approve. This reveals that the old synthetic set has very little clean approval coverage; it is not a balanced usefulness benchmark.
- The two scanned cases were rendered and visually inspected. The source facts above are visible, but local OCR capability still depends on the machine configuration.
- Every other case is copied unchanged in the adjudication draft and marked outside this focused expected-Approve review. This is not a full re-adjudication of all 25 cases.
- An independent reviewer should confirm the proposed changes before anyone scores against the draft. After sign-off, run it as a new adjudicated baseline artifact while retaining the original frozen report for historical comparison.
