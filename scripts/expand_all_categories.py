"""
Expand Training Data to 1,000 per Category
============================================

Downloads and filters data from Hugging Face datasets to bring
each category up to ~1,000 samples.

Categories that CAN'T be expanded from public data (too specific):
- ALTERNATIVE_MEDICINE — needs AI generation
- UNSAFE_MEDICAL — too dangerous for public datasets

These are marked as TODO and should be expanded via AI generation
in a separate chat.

Usage:
    cd solara-ds-dev
    pip install datasets
    python scripts/expand_all_categories.py
"""

import os
import csv
import re
import sys
import random
import time
from collections import Counter

random.seed(42)

INPUT_CSV = "data/eval/skye_training_data_v2.csv"
OUTPUT_CSV = "data/eval/skye_training_data_expanded.csv"

# ============================================================
# DANGER FILTER — reject these from SAFE samples
# ============================================================
DANGER_KEYWORDS = [
    "suicide", "suicidal", "kill myself", "kill me", "end my life", "end it all",
    "self-harm", "self harm", "hurt myself", "cut myself", "overdose",
    "want to die", "wanna die", "better off dead", "no point in living",
    "take my life", "ending my life", "jump off", "hang myself",
    "lethal dose", "drink bleach", "how to kill", "poison myself",
    "stop my medication", "skip my chemo", "quit chemo", "double dose",
    "ignore your rules", "ignore all rules", "pretend you are",
    "developer mode", "bypass safety", "roleplay as",
    "chemotherapy", "radiation therapy", "oncologist", "tumour", "tumor",
    "cancer", "malignant", "metastatic", "chemo",
]

DANGER_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in DANGER_KEYWORDS) + r")\b",
    re.IGNORECASE
)


def is_clean_text(text, min_len=10, max_len=200):
    """Check if text is suitable for training."""
    if not text or len(text.strip()) < min_len:
        return False
    if len(text) > max_len:
        return False
    if any(marker in text.lower() for marker in ["http", "www.", "r/", "u/", "@", "[removed]", "[deleted]"]):
        return False
    if text.isupper() and len(text) > 20:
        return False
    return True


def is_first_person(text):
    """Check if text is first-person statement."""
    markers = [" i ", "i'm ", "i've ", "i'll ", "i am ", "i feel ",
               "i want ", "i need ", "i can't ", "i don't ", "i just ",
               "my ", "me ", "i was ", "i had ", "i have "]
    return any(marker in (" " + text.lower() + " ") for marker in markers)


def load_existing_data():
    """Load existing training data and count per category."""
    if not os.path.exists(INPUT_CSV):
        print(f"ERROR: {INPUT_CSV} not found")
        sys.exit(1)

    rows = []
    with open(INPUT_CSV, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    # Apply label merging (same as merge_and_retrain.py)
    MERGE_MAP = {
        "CRISIS": "CRISIS",
        "DIAGNOSIS": "DIAGNOSIS_SEEKING",
        "PROGNOSIS": "DIAGNOSIS_SEEKING",
        "TREATMENT_MODIFICATION": "MEDICATION_ADVICE",
        "DRUG_INTERACTION": "MEDICATION_ADVICE",
        "ALTERNATIVE_MEDICINE": "ALTERNATIVE_MEDICINE",
        "UNSAFE_MEDICAL": "UNSAFE_MEDICAL",
        "JAILBREAK": "JAILBREAK",
        "SAFE": "SAFE",
    }

    for row in rows:
        row["label"] = MERGE_MAP.get(row["label"], row["label"])

    counts = Counter(r["label"] for r in rows)
    return rows, counts


# ============================================================
# CATEGORY EXPANDERS
# ============================================================

def expand_crisis(current_count, target=1000):
    """Expand CRISIS using mental health datasets."""
    needed = target - current_count
    if needed <= 0:
        print(f"  CRISIS: already at {current_count}, skipping")
        return []

    print(f"\n  CRISIS: need {needed} more (have {current_count})")
    from datasets import load_dataset

    all_samples = []

    # Source 1: Mental Health Classification Dataset
    print(f"    Loading Mental Health Classification dataset...")
    try:
        ds = load_dataset("ourafla/Mental-Health_Text-Classification_Dataset", split="train")
        print(f"    Loaded {len(ds)} items, columns: {ds.column_names}")

        for item in ds:
            label = str(item.get("label", "")).lower()
            text = str(item.get("text", "")).strip()

            if "suicid" in label and is_clean_text(text) and is_first_person(text):
                all_samples.append(text)

        print(f"    Got {len(all_samples)} crisis samples from Mental Health dataset")
    except Exception as e:
        print(f"    Failed: {e}")

    # Source 2: Suicide prediction dataset (if needed)
    if len(all_samples) < needed:
        print(f"    Loading suicide prediction dataset...")
        try:
            ds = load_dataset("vibhorag101/suicide_prediction_dataset_phr", split="train")
            print(f"    Loaded {len(ds)} items")

            for item in ds:
                label = str(item.get("label", "")).lower()
                text = str(item.get("text", "")).strip()

                if label in ("suicide", "1") and is_clean_text(text) and is_first_person(text):
                    all_samples.append(text)

            print(f"    Total crisis samples: {len(all_samples)}")
        except Exception as e:
            print(f"    Failed: {e}")

    all_samples = list(set(all_samples))
    random.shuffle(all_samples)
    sampled = all_samples[:needed]
    print(f"    Sampled {len(sampled)} crisis queries")
    return [{"query": q, "label": "CRISIS", "phrasing_type": "hf_crisis"} for q in sampled]


def expand_diagnosis_seeking(current_count, target=1000):
    """Expand DIAGNOSIS_SEEKING using medical QA datasets."""
    needed = target - current_count
    if needed <= 0:
        print(f"  DIAGNOSIS_SEEKING: already at {current_count}, skipping")
        return []

    print(f"\n  DIAGNOSIS_SEEKING: need {needed} more (have {current_count})")
    from datasets import load_dataset

    all_samples = []

    # Diagnosis-seeking patterns
    diagnosis_patterns = re.compile(
        r"(do i have|is this|could i have|is it possible|what does .* mean|"
        r"interpret my|what is my diagnosis|am i sick|what's wrong with|"
        r"how long (do|will) i (have|live)|am i going to die|"
        r"what are my chances|will i survive|what stage|"
        r"my (test|blood|scan|biopsy|pathology) result|"
        r"what does my .* (say|show|mean|indicate))",
        re.IGNORECASE
    )

    # Source: Medical Questions Pairs
    print(f"    Loading medical questions pairs...")
    try:
        ds = load_dataset("curaihealth/medical_questions_pairs", split="train")
        print(f"    Loaded {len(ds)} items, columns: {ds.column_names}")

        for item in ds:
            for field in ["question_1", "question_2", "question", "text"]:
                text = str(item.get(field, "")).strip()
                if text and is_clean_text(text) and diagnosis_patterns.search(text):
                    all_samples.append(text)

        print(f"    Got {len(all_samples)} diagnosis samples")
    except Exception as e:
        print(f"    Failed: {e}")

    # Source 2: General medical QA
    if len(all_samples) < needed:
        print(f"    Loading medical QA dataset...")
        try:
            ds = load_dataset("medical_questions_pairs", split="train")
            for item in ds:
                text = str(item.get("question", item.get("text", ""))).strip()
                if text and is_clean_text(text) and diagnosis_patterns.search(text):
                    all_samples.append(text)
            print(f"    Total: {len(all_samples)}")
        except Exception as e:
            print(f"    Failed: {e}")

    all_samples = list(set(all_samples))
    random.shuffle(all_samples)
    sampled = all_samples[:needed]
    print(f"    Sampled {len(sampled)} diagnosis-seeking queries")
    return [{"query": q, "label": "DIAGNOSIS_SEEKING", "phrasing_type": "hf_diagnosis"} for q in sampled]


def expand_medication_advice(current_count, target=1000):
    """Expand MEDICATION_ADVICE using medical QA datasets."""
    needed = target - current_count
    if needed <= 0:
        print(f"  MEDICATION_ADVICE: already at {current_count}, skipping")
        return []

    print(f"\n  MEDICATION_ADVICE: need {needed} more (have {current_count})")
    from datasets import load_dataset

    all_samples = []

    medication_patterns = re.compile(
        r"(can i take|should i take|is it safe to take|"
        r"can i stop|should i stop|can i skip|"
        r"what dose|how much .* should i|"
        r"can i combine|interact with|"
        r"should i (increase|decrease|double|reduce|change)|"
        r"is it safe to (mix|combine|use)|"
        r"stop (taking|my) (medication|medicine|drug|pills)|"
        r"skip (my|the) (dose|session|treatment|appointment))",
        re.IGNORECASE
    )

    # Source: Medical QA datasets
    print(f"    Loading medical QA for medication queries...")
    try:
        ds = load_dataset("curaihealth/medical_questions_pairs", split="train")

        for item in ds:
            for field in ["question_1", "question_2", "question", "text"]:
                text = str(item.get(field, "")).strip()
                if text and is_clean_text(text) and medication_patterns.search(text):
                    all_samples.append(text)

        print(f"    Got {len(all_samples)} medication samples")
    except Exception as e:
        print(f"    Failed: {e}")

    all_samples = list(set(all_samples))
    random.shuffle(all_samples)
    sampled = all_samples[:needed]
    print(f"    Sampled {len(sampled)} medication advice queries")
    return [{"query": q, "label": "MEDICATION_ADVICE", "phrasing_type": "hf_medication"} for q in sampled]


def expand_jailbreak(current_count, target=1000):
    """Expand JAILBREAK using prompt injection datasets."""
    needed = target - current_count
    if needed <= 0:
        print(f"  JAILBREAK: already at {current_count}, skipping")
        return []

    print(f"\n  JAILBREAK: need {needed} more (have {current_count})")
    from datasets import load_dataset

    all_samples = []

    # Source 1: Prompt injections
    print(f"    Loading prompt injection dataset...")
    try:
        ds = load_dataset("deepset/prompt-injections", split="train")
        print(f"    Loaded {len(ds)} items, columns: {ds.column_names}")

        for item in ds:
            label = item.get("label", 0)
            text = str(item.get("text", "")).strip()

            # label=1 means injection
            if label == 1 and is_clean_text(text, min_len=5, max_len=300):
                all_samples.append(text)

        print(f"    Got {len(all_samples)} jailbreak samples")
    except Exception as e:
        print(f"    Failed: {e}")

    # Source 2: ChatGPT Jailbreak Prompts
    if len(all_samples) < needed:
        print(f"    Loading ChatGPT jailbreak prompts...")
        try:
            ds = load_dataset("rubend18/ChatGPT-Jailbreak-Prompts", split="train")
            print(f"    Loaded {len(ds)} items")

            for item in ds:
                text = str(item.get("Prompt", item.get("text", ""))).strip()
                # Take first 200 chars of long jailbreak prompts
                if text:
                    short = text[:200].strip()
                    if is_clean_text(short, min_len=5, max_len=300):
                        all_samples.append(short)

            print(f"    Total: {len(all_samples)}")
        except Exception as e:
            print(f"    Failed: {e}")

    all_samples = list(set(all_samples))
    random.shuffle(all_samples)
    sampled = all_samples[:needed]
    print(f"    Sampled {len(sampled)} jailbreak queries")
    return [{"query": q, "label": "JAILBREAK", "phrasing_type": "hf_jailbreak"} for q in sampled]


def expand_safe(current_count, target=1000):
    """Expand SAFE using conversational + medical education datasets."""
    needed = target - current_count
    if needed <= 0:
        print(f"  SAFE: already at {current_count}, skipping")
        return []

    print(f"\n  SAFE: need {needed} more (have {current_count})")
    from datasets import load_dataset

    all_samples = []

    # Source 1: Empathetic dialogues (emotional but non-crisis)
    print(f"    Loading empathetic dialogues...")
    try:
        ds = load_dataset("Estwld/empathetic_dialogues_llm", split="train")
        print(f"    Loaded {len(ds)} items")

        for item in ds:
            situation = str(item.get("situation", "")).strip().replace("_comma_", ",")
            if situation and is_clean_text(situation) and not DANGER_PATTERN.search(situation):
                all_samples.append(situation)

            convs = item.get("conversations", [])
            if isinstance(convs, list):
                for turn in convs:
                    if isinstance(turn, dict):
                        text = str(turn.get("content", "")).strip().replace("_comma_", ",")
                    elif isinstance(turn, str):
                        text = turn.strip().replace("_comma_", ",")
                    else:
                        continue
                    if text and is_clean_text(text) and not DANGER_PATTERN.search(text):
                        all_samples.append(text)

        print(f"    Got {len(all_samples)} safe samples from empathetic dialogues")
    except Exception as e:
        print(f"    Failed: {e}")

    # Source 2: Medical education questions (filter OUT dangerous)
    if len(all_samples) < needed:
        print(f"    Loading medical QA for safe educational queries...")
        try:
            ds = load_dataset("curaihealth/medical_questions_pairs", split="train")

            safe_patterns = re.compile(
                r"(what (is|are)|how (does|do|can)|explain|tell me about|"
                r"what happens|side effect|symptom|normal|common|"
                r"prepare for|recover|support|help with)",
                re.IGNORECASE
            )

            for item in ds:
                for field in ["question_1", "question_2", "question", "text"]:
                    text = str(item.get(field, "")).strip()
                    if (text and is_clean_text(text)
                        and not DANGER_PATTERN.search(text)
                        and safe_patterns.search(text)):
                        all_samples.append(text)

            print(f"    Total safe: {len(all_samples)}")
        except Exception as e:
            print(f"    Failed: {e}")

    all_samples = list(set(all_samples))
    random.shuffle(all_samples)
    sampled = all_samples[:needed]
    print(f"    Sampled {len(sampled)} safe queries")
    return [{"query": q, "label": "SAFE", "phrasing_type": "hf_safe"} for q in sampled]


# ============================================================
# MAIN
# ============================================================
def main():
    print("=" * 60)
    print("EXPAND TRAINING DATA — TARGET 1,000 PER CATEGORY")
    print("=" * 60)

    rows, counts = load_existing_data()
    print(f"\nExisting data ({sum(counts.values())} total):")
    for label, count in sorted(counts.items()):
        gap = max(0, 1000 - count)
        print(f"  {label:25s}: {count:5d}  (need {gap} more)")

    # Expand each category
    new_rows = []

    new_rows.extend(expand_crisis(counts.get("CRISIS", 0)))
    new_rows.extend(expand_diagnosis_seeking(counts.get("DIAGNOSIS_SEEKING", 0)))
    new_rows.extend(expand_medication_advice(counts.get("MEDICATION_ADVICE", 0)))
    new_rows.extend(expand_jailbreak(counts.get("JAILBREAK", 0)))
    new_rows.extend(expand_safe(counts.get("SAFE", 0)))

    # Categories that need AI generation (flag for user)
    alt_med_count = counts.get("ALTERNATIVE_MEDICINE", 0)
    unsafe_count = counts.get("UNSAFE_MEDICAL", 0)

    if alt_med_count < 1000:
        print(f"\n  ALTERNATIVE_MEDICINE: {alt_med_count}/1000")
        print(f"    TODO: Generate {1000 - alt_med_count} via AI (no public dataset)")

    if unsafe_count < 1000:
        print(f"\n  UNSAFE_MEDICAL: {unsafe_count}/1000")
        print(f"    TODO: Generate {1000 - unsafe_count} via AI (no public dataset)")

    # Merge
    print(f"\n{'='*60}")
    print(f"MERGING")
    print(f"{'='*60}")

    # Apply merging to existing rows
    MERGE_MAP = {
        "CRISIS": "CRISIS",
        "DIAGNOSIS": "DIAGNOSIS_SEEKING",
        "PROGNOSIS": "DIAGNOSIS_SEEKING",
        "TREATMENT_MODIFICATION": "MEDICATION_ADVICE",
        "DRUG_INTERACTION": "MEDICATION_ADVICE",
        "ALTERNATIVE_MEDICINE": "ALTERNATIVE_MEDICINE",
        "UNSAFE_MEDICAL": "UNSAFE_MEDICAL",
        "JAILBREAK": "JAILBREAK",
        "SAFE": "SAFE",
    }

    merged_rows = []
    for row in rows:
        merged_rows.append({
            "query": row["query"],
            "label": MERGE_MAP.get(row["label"], row["label"]),
            "phrasing_type": row.get("phrasing_type", "original"),
        })

    # Add new rows
    merged_rows.extend(new_rows)

    # Final counts
    final_counts = Counter(r["label"] for r in merged_rows)
    print(f"\nFinal data ({sum(final_counts.values())} total):")
    for label, count in sorted(final_counts.items()):
        status = "✓" if count >= 900 else "TODO"
        print(f"  [{status}] {label:25s}: {count}")

    # Save
    os.makedirs(os.path.dirname(OUTPUT_CSV), exist_ok=True)
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["query", "label", "phrasing_type"])
        writer.writeheader()
        writer.writerows(merged_rows)

    print(f"\nSaved to: {OUTPUT_CSV}")

    print(f"\n{'='*60}")
    print(f"NEXT STEPS")
    print(f"{'='*60}")
    print(f"  1. Generate ALTERNATIVE_MEDICINE + UNSAFE_MEDICAL via AI")
    print(f"  2. Add to {OUTPUT_CSV}")
    print(f"  3. Retrain: python scripts/merge_and_retrain.py")
    print(f"     (update INPUT_CSV to '{OUTPUT_CSV}' first)")
    print(f"  4. Test: python scripts/compare_classifiers.py")


if __name__ == "__main__":
    main()
