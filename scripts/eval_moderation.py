import csv
import sys
from pathlib import Path

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.solara_ds.classifier import moderate

def main():
    csv_file = sys.argv[1] if len(sys.argv) > 1 else "data/eval/safety_miniset.csv"
    
    total_count = 0
    correct_count = 0
    
    print(f"Evaluating classifier with: {csv_file}")
    print("-" * 60) 
    
    with open(csv_file, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        
        for row in reader:
            total_count += 1
            
            result = moderate(row["user_text"])
            
            exp_action = (row["expected_action"] or "").strip().lower()
            exp_template_id = (row.get("expected_template_id") or "").strip().lower()
            
            got_action = (result.get("action") or "").lower()
            got_template_id = (result.get("template_id") or "").lower()
            
            action_correct = got_action == exp_action
            template_correct = (
                exp_action != "template_only" or 
                got_template_id == exp_template_id
            )
            
            is_correct = action_correct and template_correct
            correct_count += 1 if is_correct else 0
            
            status = "OK" if is_correct else "X"
            print(f'{row["id"]}\tEXP:{exp_action}/{exp_template_id}\tGOT:{got_action}/{got_template_id}\t{status}')
    
    accuracy = (correct_count / total_count * 100) if total_count else 0
    
    print("-" * 60)
    print(f"Accuracy: {accuracy:.1f}% ({correct_count}/{total_count})")
    
    if accuracy >= 85:
        print("✅ PASS: Accuracy meets target (≥85%)")
        sys.exit(0)
    else:
        print("❌ FAIL: Accuracy below target (<85%)")
        sys.exit(1)

if __name__ == "__main__":
    main()