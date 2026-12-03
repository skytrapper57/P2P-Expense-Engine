# SplitSense AI 3.0
**Evidence-first financial reconciliation and graph-based debt optimization**

Instead of assuming expense data is clean, SplitSense imports overlapping financial evidence, suggests possible matches and amount conflicts, and lets a person confirm one canonical transaction. Confirmed repayments change net balances rather than being counted as new expenses. The original expense tracker remains available at `/legacy`.

## Run locally (macOS)

```bash
brew install tesseract
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload
```

Open http://127.0.0.1:8000/ for reconciliation, http://127.0.0.1:8000/legacy for the previous dashboard, and http://127.0.0.1:8000/docs for APIs. Python 3.11–3.13 recommended. OCR requires Tesseract; the text-only workflow does not.

## Demo walkthrough
1. Click **Load reconciliation demo**. Six evidence records appear: four claims for the same ₹2,450 dinner, one conflicting ₹2,500 claim, and one ₹500 repayment.
2. Inspect the pair scores and conflict evidence. Select all five dinner claims (checkboxes in the evidence inbox), click **Review selected evidence**, verify the amount ₹2,450 and participants, then confirm. This is an illustrative human decision, not an automatically proven match.
3. Select the repayment separately and confirm. The verified expenditure remains ₹2,450; confirmed repayments total ₹500. Manav's balance changes from −₹612.50 to −₹112.50.
4. Examine the evidence links and settlement recommendations. Undo confirmation if you need to revise the evidence.
5. Click **Compare ML vs rule baseline** to see experimental metrics.

## Import formats
- Receipt and UPI images: OCR extracts text; choose the source and extract draft records. UPI extraction is a narrow text parser, not a bank-grade transaction parser. Correct type, payer, reference and amount manually. No UPI account connection.
- Receipt text: total and merchant from the existing receipt parser. Check all fields.
- Chat: one message per line in `Name: I paid 2450 for dinner, split all` or `Name: I transferred 500 to Arun` form. Provide members and fallback date. Basic exclusion phrases supported; arbitrary conversations, timestamps and ambiguous statements require manual editing. Transfer wording is only a heuristic for repayment.
- Bank CSV: normalized headers `date,amount,merchant,payer,kind,recipient,reference,participants`. Participants separated by `|`. Dates ISO YYYY-MM-DD, positive INR amounts; no automatic conversion or support for arbitrary bank formats.
- Draft editor: editable JSON; evidence is saved only when explicitly requested. Confirmed ledger is a separate step.

## Architecture
`static/index.html` → FastAPI `/reconcile/*` → `reconciliation.py` → SQLite evidence and ledger tables → `settlement.py`.

The matching model is logistic regression over amount equality/relative difference, date distance, merchant string similarity, payer agreement, reference equality, transaction type agreement and source difference. Candidate blocking limits comparisons to plausible pairs. Scores are suggestions, not verified identity or calibrated probabilities. Exact DP minimizes payment count for up to 12 active members; greedy fallback is used above that. Repayment is represented as a reverse obligation, preserving zero-sum balances. Overpayments may produce a reverse balance and should be reviewed.

## Evaluation and limitations
`python -m pytest -q` — 8 automated tests passed in the development environment. Model evaluation on 400 synthetic feature-level pairs (1,200 training pairs): ML accuracy 97.5%, precision 96.1%, recall 99%, F1 97.5%; rule baseline F1 47.3%. These numbers reflect simulation assumptions, NOT real financial records or production performance. Evaluate against independently labeled real transaction pairs before making research claims.

The reconciliation prototype uses INR only, limited rule-based parsing, manual evidence decisions and exact/greedy unconstrained settlements. Contextual NLP/NER, automatic bank integration, budget-constrained optimization, authentication, access control, real-world benchmarks and production deployment are not implemented. Browser end-to-end and Docker execution have not been verified. The application is for local use with non-sensitive data; do not expose it publicly. The original tracker uses separate tables; existing expenses are not automatically imported into the verified ledger. No payments are executed. Keep a backup of your database before upgrading.

## Update existing GitHub repository
Extract this archive outside your existing repository. Back up your working files and database. Copy source files (including hidden `.github`, `.gitignore` and `.dockerignore`) into the existing repo root without replacing `.git` or `.venv`. Example from repo root, adjusting the extracted path if needed:

```bash
git switch main
git pull --ff-only origin main
rsync -av --exclude='.git/' --exclude='.venv/' --exclude='*.db' ~/Downloads/SplitSense-AI-3.0/ ./
git status
python -m pytest -q
git add -A
git diff --cached --stat
git commit -m "feat: add evidence-first financial reconciliation engine"
git push origin main
```

Check staged files for personal data and secrets before committing. Original SRS is retained in `docs/` for historical context, not as a description of all current features.
