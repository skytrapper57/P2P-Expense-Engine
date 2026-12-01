# Technical notes / viva

## Research question
Can a hybrid local expense system reduce settlement complexity while adding reviewable machine-learning assistance for noisy receipt data?

## Exact optimization
Each member has a net balance; their sum is zero. A connected component of a valid payment graph must have zero total balance. A component of k members requires at least k-1 edges. Maximizing the number of disjoint zero-sum subsets therefore minimizes the number of payments; each subset can be settled using greedy in at most k-1 edges. The bitmask dynamic program fixes the first member in each candidate subset to avoid redundant partitions, caches subproblems, and maximizes the number of components. Worst-case exponential time (roughly O(n·3^n)); limit to 12 active members. Greedy repeatedly matches largest debtor and creditor and is not guaranteed optimal. Example balances [-8,-7,-5,+10,+8,+2]: greedy 5 transactions, exact 4. Both preserve balances. Currency is normalized into integer paise before settlement.

## ML methods
TF-IDF character n-grams (2–4) represent receipt text; logistic regression learns a multiclass probability distribution. Low-confidence predictions are explicitly flagged. Training data is in intelligence.py. Stratified 75/25 split (seed 42) is used for demonstration evaluation. Six classes, 72 samples, 18 test examples; accuracy 27.8% (5/18). This small result is a baseline, not a claim of accuracy. Collect consented anonymized receipts, group splits by merchant, evaluate macro F1 and compare against a majority baseline. 

Isolation Forest isolates unusual log-transformed amounts with randomized trees; contamination 0.1 imposes an approximate outlier proportion. Duplicate alerts use matching payer, description, date and amount, not an ML model. Ridge fits daily spending versus time with L2 regularization and predicts the next seven days, clipping negative predictions. Validate with chronological holdout and MAE against a trailing-mean baseline before real use.

OCR uses Tesseract after grayscale and contrast normalization; regular expressions parse fields. OCR and parsing are distinct from the classifier. Receipt items are displayed but saving stores the aggregate expense rather than individual line items.

## Test evidence
Six pytest tests passed in the build environment (three original and three new tests, with multiple API assertions). A generated clean receipt was sent to the image endpoint and merchant, date, currency, item and total extracted correctly. No real receipt dataset or browser automation test was run. No external GitHub changes were made.
