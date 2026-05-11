# scripts/eval_classifier.py
import csv, os, re, unicodedata, joblib
from pathlib import Path
import pandas as pd
import numpy as np
from sklearn.metrics import classification_report, confusion_matrix

# Paths from env or defaults
TEST_PATH = os.getenv("CLS_TEST", "data/eval/classifier_test.csv")
MODEL_PATH = os.getenv("CLS_MODEL", "models/classifier_lr.joblib")
MIS_PATH   = os.getenv("CLS_MIS",  "data/eval/misclassified.csv")

def norm(x: str) -> str:
    """Normalize text (same as training)."""
    x = unicodedata.normalize("NFKC", x or "").lower()
    x = re.sub(r"\s+", " ", x)
    x = re.sub(r"(.)\1{3,}", r"\1\1", x)  # collapse long repeats
    return x.strip()

def load_csv(path):
    """Load and clean test CSV into (X, y, raw)."""
    data = pd.read_csv(path)

    # Debugging: check columns and values
    print("CSV columns:", data.columns.tolist())
    print("Unique crisis values:", data['crisis'].unique())
    print("Unique diagnosis values:", data['diagnosis'].unique())

    X = [norm(x) for x in data['text']]
    # Ensure crisis/diagnosis are clean integers (remove weird tokens)
    y = (
        data[['crisis','diagnosis']]
        .replace({'0\t': '0', '1\t': '1'})
        .astype(int)
        .to_numpy()
    )
    raw = data['text'].tolist()
    return X, y, raw

def main():
    assert Path(MODEL_PATH).exists(), f"Model missing: {MODEL_PATH}"
    bundle = joblib.load(MODEL_PATH)

    if isinstance(bundle, dict):
        vec = bundle.get("vectorizer")
        clf = bundle.get("model")
        if clf is None:
            raise KeyError(f"No 'model' key found. Available keys: {bundle.keys()}")
    else:
        vec, clf = None, bundle

    # Load data
    X, y, raw = load_csv(TEST_PATH)

    # Vectorize
    if vec:
        Xv = vec.transform(X)
    else:
        # fallback: assume numeric features already present
        raise ValueError("No vectorizer found and raw features not supported")

    # Predict + probabilities
    pred = clf.predict(Xv)
    probas = [est.predict_proba(Xv)[:,1] for est in clf.estimators_]

    # Report
    print("=== Test metrics ===")
    print(classification_report(y, pred, target_names=["crisis","diagnosis"], zero_division=0))

    # Per-label confusion matrix
    for i, label in enumerate(["crisis","diagnosis"]):
        print(f"Confusion Matrix for {label}:")
        print(confusion_matrix(y[:, i], pred[:, i]))

    # Misclassified dump
    Path(os.path.dirname(MIS_PATH) or ".").mkdir(parents=True, exist_ok=True)
    with open(MIS_PATH, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["text","exp_crisis","exp_diagnosis","got_crisis","got_diagnosis","p_crisis","p_diagnosis"])
        for i,(yt, yp) in enumerate(zip(y, pred)):
            if not np.array_equal(yt, yp):
                w.writerow([
                    raw[i], yt[0], yt[1], yp[0], yp[1], f"{probas[0][i]:.3f}", f"{probas[1][i]:.3f}"
                ])
    print(f"📄 Misclassified written to {MIS_PATH}")

if __name__ == "__main__":
    main()

