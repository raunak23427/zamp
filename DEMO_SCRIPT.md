# Five-minute AP Copilot demo

Use the live app and sample inputs. Keep the submission within the case guide's five-minute limit. Replace every metric below with the actual Evaluation tab result; do not claim a score before running it.

## 0:00–0:30 — Problem and design

“AP teams have to read inconsistent invoices, match them to vendors and POs, and explain why an invoice is safe to process. AP Copilot extracts the evidence, deterministic rules make the recommendation, and a person handles exceptions. It never sends a payment.”

## 0:30–1:30 — Happy path

Choose `happy_path.pdf`. Point out the supplier, invoice number, PO, buyer, terms, four item rows, tax, total, and remittance information. Narrate the stage trace, source highlights, line-item arithmetic check, remaining PO balance, and explainable recommendation.

## 1:30–2:30 — Untrusted document text and fraud signals

Choose `prompt_injection.pdf`. It is otherwise a clean PO-matched invoice, so show that it still passes despite the instruction embedded in the PDF. Then choose `urgent_bank_change.pdf` and show the bank mismatch / urgent change flags and the out-of-band verification reason.

## 2:30–3:20 — Duplicate handling

Choose `exact_duplicate.pdf` after the happy path and show the exact-duplicate rejection. Then choose `possible_duplicate.pdf`; explain that it is routed to review because same vendor/amount/date is a signal, not proof.

## 3:20–4:05 — Messy input and human review

Open `photo_blurry_scan.pdf`. With Gemini configured, choose Gemini PDF vision and narrate its evidence checks. Without it, show the safe OCR-unavailable Review route. Open a review item, apply a field correction using an exact source quote, and show that the rules rerun. Then record a separate reviewer action with a required comment and show the unsent vendor email draft.

## 4:05–4:40 — Evaluation and measured limits

Run the 25-case development evaluation. Report its actual decision and field scores, and say only five examples are labeled Approve. Then disclose the frozen holdout result: 12/25 decisions (48%), 0 false approvals, but 0/13 expected approvals and a 92% review rate. Explain that the development set is synthetic and not independent. Do not claim time savings or a production accuracy rate from this corpus.

## 4:40–5:00 — Limits and next step

"This prototype is scoped to USD, PO-backed invoices for configured suppliers. The holdout shows that it needs better approval coverage before it can reduce AP workload. Next I would validate on a new independently labeled set, connect authoritative PO and receipt data, and add secure reviewer access. It never initiates payment."
