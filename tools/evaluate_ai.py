import csv
import sys
from pathlib import Path
from collections import defaultdict

import numpy as np
from PIL import Image

ROOT = Path(r"C:\Users\ncm\Downloads\Testing")
CLASSES = ["glioma", "meningioma", "notumor", "pituitary"]
OUTPUT = Path("ai_testing_results.csv")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_service.app import pipeline
from ai_service.app.models import onnx_classifier as oc
from ai_service.app.models.base import registry

print("Loading model...")
n = oc.register_trained(registry)
print("Models loaded:", n, "| Errors:", oc.LOAD_ERRORS or "none")

if n == 0:
    sys.exit("ERROR: No trained model loaded.")

confusion = defaultdict(lambda: defaultdict(int))
results = []
correct = 0
total = 0
failed = 0

for expected in CLASSES:
    folder = ROOT / expected
    files = sorted(
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png")
    )

    print(f"\nTesting {expected}: {len(files)} images")

    for i, path in enumerate(files, 1):
        try:
            with Image.open(path) as im:
                g = np.asarray(im.convert("L"), dtype=np.float32)

            prepared = pipeline._prepare(g)
            r = registry.run_diagnosis(
                [{"array": prepared, "file_id": 1}],
                {"specialty": "Neurology", "modality": "MRI brain"}
            )

            if not r.available or not r.predictions:
                failed += 1
                print("FAILED:", path.name, r.reason)
                continue

            predicted = r.predictions[0].label
            score = r.predictions[0].score

            total += 1
            confusion[expected][predicted] += 1

            is_correct = predicted.lower() == expected.lower()
            if is_correct:
                correct += 1

            results.append({
                "file": str(path),
                "expected": expected,
                "predicted": predicted,
                "confidence": round(float(score), 6),
                "correct": is_correct
            })

            if i % 50 == 0:
                print(f"  Processed {i}/{len(files)}")

        except Exception as e:
            failed += 1
            print("ERROR:", path.name, str(e))

print("\n" + "=" * 55)
print("FULL TESTING RESULTS")
print("=" * 55)

if total == 0:
    sys.exit("No images were successfully evaluated.")

print(f"Successfully evaluated: {total}")
print(f"Failed: {failed}")
print(f"Correct: {correct}")
print(f"Incorrect: {total - correct}")
print(f"Overall accuracy: {correct / total:.2%}")

print("\nPER-CLASS RESULTS")
for cls in CLASSES:
    count = sum(confusion[cls].values())
    right = confusion[cls][cls]
    accuracy = right / count if count else 0
    print(f"{cls:12} {right:4}/{count:<4} Accuracy: {accuracy:.2%}")

print("\nCONFUSION MATRIX")
print("Rows = Expected | Columns = Predicted")
print(f"{'':12}" + "".join(f"{c[:10]:>12}" for c in CLASSES))

for expected in CLASSES:
    row = f"{expected:12}"
    for predicted in CLASSES:
        row += f"{confusion[expected][predicted]:12}"
    print(row)

with OUTPUT.open("w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=[
        "file", "expected", "predicted", "confidence", "correct"
    ])
    writer.writeheader()
    writer.writerows(results)

print("\nDetailed results saved to:", OUTPUT.resolve())
print("Evaluation complete.")
