# SplitSense AI
AI-powered peer-to-peer expense intelligence and graph optimization. Academic local prototype, evolved from P2P Expense Engine.

## Quick start (macOS)
```bash
brew install tesseract
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload
```
Open http://127.0.0.1:8000 and click **Load demo data**. API documentation: http://127.0.0.1:8000/docs. Python 3.11+ recommended. On Windows install Tesseract and add it to PATH; activate with `.venv\Scripts\Activate.ps1`. On Linux install `tesseract-ocr` with your package manager. Text receipt parsing works without Tesseract.

Docker alternative: `docker build -t splitsense .` then `docker run --rm -p 127.0.0.1:8000:8000 -e EXPENSE_DB=/data/expense.db -v splitsense-data:/data splitsense`. Docker build was not tested here.

## Implemented features
- Local group ledger, SQLite persistence, equal splits, manual INR exchange rates, deletion.
- Tesseract OCR and regex extraction; review before saving, no automatic payments.
- Character n-gram TF-IDF + logistic regression, six categories, probability and review flag.
- Isolation Forest on log amounts (minimum 10 records) and exact-field duplicate rules.
- Ridge regression on daily spending for seven days after last recorded date (minimum seven distinct dates). Missing days assumed zero.
- Original obligation graph, greedy baseline and exact minimum settlement for up to 12 nonzero balances; greedy fallback thereafter.
- Responsive HTML/CSS/JS dashboard, sample receipt, synthetic demo history, API docs.

## Architecture
Browser → FastAPI → SQLite ledger / OCR parser / ML services / settlement optimizer → dashboard JSON.
`main.py`: endpoints, validation, persistence. `intelligence.py`: training data, model inference, evaluation, receipt parsing. `settlement.py`: original algorithms and exact optimization. `static/index.html`: dashboard. `tests/`: tests. `docs/`: original SRS, sample receipt, evaluation and presentation notes.

## Academic demonstration
1. Load demo data; inspect spending, forecast and anomaly alerts.
2. Upload `docs/sample-receipt.png`, review OCR and populate expense form; choose payer and participants, save.
3. Switch graph between original and optimized. Show greedy vs exact count.
4. Run ML evaluation; explain limited generalization and review mechanism.
5. Run `python -m pytest -q`.

## Scope and limitations
Local single-user prototype: no JWT/authentication, access controls, PostgreSQL, cloud receipt storage, real-time collaboration, real exchange-rate service, or payment integration. Do not expose publicly or use real sensitive financial data. Receipt images are processed in memory and not retained; parser supports simple trailing decimal amounts and ISO dates; manual verification required. Only equal splits. Group membership is implicit in expense rows; users are names, not accounts. Classifier uses 72 hand-authored examples; holdout accuracy is 5/18 (27.8%) in the tested environment, not production-quality. Probabilities are not calibrated. Anomaly flags are not proof of fraud. Forecast is experimental and not backtested. Original SRS is preserved but not fully implemented. Frontend uses vanilla JS rather than proposed React. SQLite chosen for local simplicity. Database schema differs from any pre-existing database; back up old files and use a fresh DB. No browser automation or Docker build verified.
