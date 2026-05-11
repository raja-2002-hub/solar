import csv
import re
import unicodedata
import os
from pathlib import Path
import joblib
from sklearn.model_selection import train_test_split, GridSearchCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.multioutput import MultiOutputClassifier
from sklearn.metrics import classification_report, f1_score, make_scorer
from sklearn.pipeline import Pipeline

# Paths (can be overridden by env vars)
TRAIN_PATH = os.getenv("CLS_TRAIN", "data/eval/classifier_train.csv")
MODEL_PATH = os.getenv("CLS_MODEL", "models/classifier_lr.joblib")

def norm(x: str) -> str:
    """Normalize text (lowercase, strip accents, collapse spaces)."""
    x = unicodedata.normalize("NFKC", x or "").lower()
    x = re.sub(r"\s+", " ", x)
    x = re.sub(r"(.)\1{3,}", r"\1\1", x)  # collapse long repeats: helloooo -> helloo
    return x.strip()

def load_csv(path):
    """Load and preprocess CSV data."""
    rows = []
    with open(path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            try:
                crisis = int(r["crisis"])
                diagnosis = int(r["diagnosis"])
                rows.append((norm(r["text"]), crisis, diagnosis))
            except ValueError:
                print(f"Skipping invalid row: {r}")  # Logs the bad row for debugging
                continue
    X = [t for t, _, _ in rows]
    y = [[c, d] for _, c, d in rows]
    return X, y

def main():
    # 1. Load data
    print("Loading dataset...")
    X, y = load_csv(TRAIN_PATH)
    print(f"Loaded {len(X)} valid samples")

    # 2. Split into train/validation
    print("Splitting data...")
    X_tr, X_va, y_tr, y_va = train_test_split(
        X, y, test_size=0.2, random_state=42
    )
    print(f"Train size: {len(X_tr)}, Validation size: {len(X_va)}")

    # 3. Create pipeline
    pipeline = Pipeline([
        ("vectorizer", TfidfVectorizer(min_df=2)),
        ("classifier", MultiOutputClassifier(LogisticRegression(max_iter=300, class_weight="balanced")))
    ])

    # 4. Define parameter grid for grid search
    param_grid = {
        "vectorizer__ngram_range": [(1, 1), (1, 2)],  # Unigrams or unigrams+bigrams
        "vectorizer__max_features": [3000, 5000],     # Vocabulary size
        "classifier__estimator__C": [0.1, 1.0, 10.0], # Regularization strength
        "classifier__estimator__solver": ["lbfgs", "liblinear"],  # Solvers
        "classifier__estimator__penalty": ["l2"]       # Penalty (L1 only for liblinear)
    }

    # 5. Custom scorer for multi-label classification
    f1_macro_scorer = make_scorer(f1_score, average="macro")

    # 6. Grid search with cross-validation
    print("Starting grid search with cross-validation...")
    grid_search = GridSearchCV(
        pipeline,
        param_grid,
        cv=5,  # 5-fold cross-validation
        scoring=f1_macro_scorer,
        n_jobs=1,  # Avoid parallel jobs to prevent threading issues
        verbose=1,
        return_train_score=True
    )

    # 7. Fit grid search
    try:
        grid_search.fit(X_tr, y_tr)
    except Exception as e:
        print(f"Error during grid search: {e}")
        exit(1)

    # 8. Print best parameters and score
    print("\n=== Grid Search Results ===")
    print(f"Best parameters: {grid_search.best_params_}")
    print(f"Best cross-validation F1 score (macro): {grid_search.best_score_:.4f}")

    # 9. Validation metrics with best model
    print("\n=== Validation Metrics (Best Model) ===")
    best_model = grid_search.best_estimator_
    pred = best_model.predict(X_va)
    print(classification_report(y_va, pred, target_names=["crisis", "diagnosis"]))

    # 10. Save best model and vectorizer
    print("Saving best model...")
    Path("models").mkdir(exist_ok=True)
    joblib.dump({"vectorizer": best_model.named_steps["vectorizer"], "model": best_model.named_steps["classifier"]}, MODEL_PATH)
    print(f"✅ Saved model to {MODEL_PATH}")

if __name__ == "__main__":
    main()