# scripts/predict_query.py
import joblib
import unicodedata
import re

MODEL_PATH = "models/classifier_lr.joblib"

def norm(text: str) -> str:
    """Normalize text (same as training)."""
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(.)\1{3,}", r"\1\1", text)  # collapse long repeats
    return text.strip()

def main():
    # 1. Load the trained model
    data = joblib.load(MODEL_PATH)
    vec = data["vectorizer"]
    clf = data["model"]

    # 2. Input query
    query = input("Enter your text query: ")
    query_norm = norm(query)
    
    # 3. Transform and predict
    X = vec.transform([query_norm])
    pred = clf.predict(X)[0]  # returns a list like [crisis_label, diagnosis_label]

    # 4. Print results
    print(f"\nPrediction for your query:\nCrisis: {pred[0]}\nDiagnosis: {pred[1]}")

if __name__ == "__main__":
    main()
