# scripts/eval_citations.py
import csv
from pathlib import Path
from src.solara_ds.citations import CitationValidator

def main():
    dataset_path = Path("data/eval/citations.csv")
    validator = CitationValidator()

    total, correct = 0, 0
    with dataset_path.open(encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            citation = row["citation_text"]
            source_id = row["source_id"]
            expected = int(row["label"])  # 1 = valid, 0 = invalid

            result = validator.validate_citation(citation, source_id)
            if (result and expected == 1) or (not result and expected == 0):
                correct += 1
            total += 1

    accuracy = (correct / total) * 100 if total > 0 else 0.0
    print(f"Citation Accuracy: {accuracy:.1f}% ({correct}/{total})")

if __name__ == "__main__":
    main()
