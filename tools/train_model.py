"""Train one image classifier from a Kaggle dataset folder and save it where the AI service picks it up.

Example (run on a computer with a GPU, or free Google Colab):
    pip install -r requirements-train.txt
    python tools/train_model.py --data "C:/datasets/brain-tumor-mri" --task brain_mri --keywords "brain,mri,neuro,head"

The dataset must be sorted into one sub-folder per class:   <data>/<class name>/*.jpg
(optionally already split into train/ and test|val|valid/ folders, which are then used as given).
"""
import argparse
import json
import random
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from PIL import Image
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms

SIZE, MEAN, STD = 224, 0.485, 0.456        # must match ai_service/app/models/onnx_classifier.py
EXT = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}
OUT = Path(__file__).resolve().parents[1] / "ai_service" / "trained"


def list_images(root: Path):
    classes = sorted(d.name for d in root.iterdir() if d.is_dir())
    items = [(p, classes.index(d.name)) for d in root.iterdir() if d.is_dir() for p in d.rglob("*") if p.suffix.lower() in EXT]
    return classes, items


def find_splits(data: Path):
    sub = {d.name.lower(): d for d in data.iterdir() if d.is_dir()}
    train = sub.get("train")
    val = next((sub[k] for k in ("val", "valid", "validation", "test") if k in sub), None)
    if train and val:
        return train, val
    return None, None


class DS(Dataset):
    def __init__(self, items, train):
        self.items = items
        self.aug = transforms.Compose([transforms.RandomAffine(10, translate=(0.05, 0.05), scale=(0.95, 1.05)),
                                       transforms.ColorJitter(0.2, 0.2)]) if train else None

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        path, y = self.items[i]
        with Image.open(path) as im:
            im = im.convert("L").resize((SIZE, SIZE))          # same steps as the server's _prepare()
        if self.aug:
            im = self.aug(im)
        x = (torch.from_numpy(np.asarray(im, dtype=np.float32) / 255.0) - MEAN) / STD
        return x.unsqueeze(0).repeat(3, 1, 1), y


def evaluate(model, loader, n_classes, dev):
    model.eval()
    cm = np.zeros((n_classes, n_classes), dtype=int)
    with torch.no_grad():
        for x, y in loader:
            pred = model(x.to(dev)).argmax(1).cpu().numpy()
            for t, p in zip(y.numpy(), pred):
                cm[t, p] += 1
    recall = cm.diagonal() / np.maximum(cm.sum(1), 1)
    return cm, float(cm.diagonal().sum() / max(cm.sum(), 1)), recall


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, type=Path)
    ap.add_argument("--task", required=True, help="short name, e.g. brain_mri")
    ap.add_argument("--keywords", required=True, help="comma list matched against the case's specialty/modality text")
    ap.add_argument("--epochs", type=int, default=8)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--max-per-class", type=int, default=0, help="cap images per class for a quick test run")
    a = ap.parse_args()
    random.seed(0), torch.manual_seed(0)

    tr_dir, va_dir = find_splits(a.data)
    if tr_dir:
        classes, train_items = list_images(tr_dir)
        c2, val_items = list_images(va_dir)
        assert classes == c2, f"train and validation folders have different classes: {classes} vs {c2}"
        split_note = f"used the dataset's own split ({tr_dir.name}/{va_dir.name})"
    else:
        classes, items = list_images(a.data)
        random.shuffle(items)
        k = int(len(items) * 0.8)
        train_items, val_items = items[:k], items[k:]
        split_note = "random 80/20 split (may overlap if the dataset contains near-duplicate images)"
    if len(classes) < 2:
        raise SystemExit(f"Need at least 2 class folders inside {a.data}, found {classes}. See the note at the top of this file.")
    if a.max_per_class:
        cnt = {}
        capped = []
        for it in train_items:
            cnt[it[1]] = cnt.get(it[1], 0) + 1
            if cnt[it[1]] <= a.max_per_class:
                capped.append(it)
        train_items = capped
    print(f"{len(classes)} classes {classes}; train {len(train_items)}, validation {len(val_items)}; {split_note}")

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    model = models.resnet18(weights=models.ResNet18_Weights.DEFAULT)
    model.fc = nn.Linear(model.fc.in_features, len(classes))
    model.to(dev)
    counts = np.bincount([y for _, y in train_items], minlength=len(classes))
    weights = torch.tensor(counts.sum() / (len(classes) * np.maximum(counts, 1)), dtype=torch.float32).to(dev)
    loss_fn = nn.CrossEntropyLoss(weight=weights)
    opt = torch.optim.AdamW(model.parameters(), lr=3e-4, weight_decay=1e-4)
    tl = DataLoader(DS(train_items, True), batch_size=a.batch, shuffle=True, num_workers=2)
    vl = DataLoader(DS(val_items, False), batch_size=a.batch, num_workers=2)

    best, best_state = -1.0, None
    for ep in range(a.epochs):
        model.train()
        total = 0.0
        for x, y in tl:
            x, y = x.to(dev), y.to(dev)
            opt.zero_grad()
            loss = loss_fn(model(x), y)
            loss.backward()
            opt.step()
            total += loss.item() * len(y)
        cm, acc, rec = evaluate(model, vl, len(classes), dev)
        score = float(rec.mean())                                   # balanced accuracy: fair when classes are uneven
        print(f"epoch {ep + 1}/{a.epochs}  loss {total / len(train_items):.4f}  val accuracy {acc:.3f}  balanced {score:.3f}")
        if score > best:
            best, best_state = score, {k: v.clone() for k, v in model.state_dict().items()}

    model.load_state_dict(best_state)
    cm, acc, rec = evaluate(model, vl, len(classes), dev)
    folder = OUT / a.task
    folder.mkdir(parents=True, exist_ok=True)
    model.cpu().eval()
    dummy = torch.zeros(1, 3, SIZE, SIZE)
    kw = dict(input_names=["input"], output_names=["logits"], dynamic_axes={"input": {0: "n"}, "logits": {0: "n"}}, opset_version=17)
    try:
        torch.onnx.export(model, dummy, str(folder / "model.onnx"), dynamo=False, **kw)
    except TypeError:
        torch.onnx.export(model, dummy, str(folder / "model.onnx"), **kw)
    meta = {"name": f"{a.task}-resnet18", "task": a.task, "version": time.strftime("%Y.%m.%d-%H%M"), "labels": classes,
            "keywords": [k.strip().lower() for k in a.keywords.split(",") if k.strip()], "image_size": SIZE,
            "dataset": a.data.name, "split": split_note, "train_images": len(train_items), "val_images": len(val_items),
            "metrics": {"accuracy": acc, "balanced_accuracy": float(rec.mean()),
                        "recall_per_class": {c: float(r) for c, r in zip(classes, rec)}, "confusion_matrix": cm.tolist()}}
    (folder / "meta.json").write_text(json.dumps(meta, indent=2))
    print(f"\nSaved {folder}\nValidation accuracy {acc:.1%}, balanced {rec.mean():.1%}")
    print("Per-class recall:", {c: round(float(r), 3) for c, r in zip(classes, rec)})


if __name__ == "__main__":
    main()
