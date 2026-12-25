# Train the AI from your Kaggle datasets

The website's AI slot is empty on purpose: it says "model not available" until you train and add a model.
This guide fills it. One dataset = one model ("task"). Cases are routed to a task by their Specialty / Modality text.

## 1. Check each dataset's folder layout
Unzip each download. The trainer needs one sub-folder per class:
```
brain-tumor-mri/Training/glioma/*.jpg      brain-tumor-mri/Testing/glioma/*.jpg
```
Pass the folder that directly contains the class folders (or contains `train/` and `test|val|valid/`).
If a dataset instead ships label files (`.txt`/`.xml`/`.json`, for example fracture datasets in YOLO box format) or
masks (CT segmentation sets), it cannot be trained as-is with this script. Send me its folder listing and I will adapt it.

## 2. Train (a free Google Colab GPU is the easiest; a laptop CPU works but is slow)
```
pip install -r requirements-train.txt
python tools/train_model.py --data "PATH/TO/brain-tumor-mri/Training" --task brain_mri --keywords "brain,mri,neuro,head"
python tools/train_model.py --data "PATH/TO/knee-osteoporosis"        --task knee_xray  --keywords "knee,osteopor,bone density"
python tools/train_model.py --data "PATH/TO/bone-fracture"            --task bone_fracture --keywords "fracture,orthop,bone,trauma"
```
Add `--max-per-class 200 --epochs 2` first for a quick test run. Each run prints validation accuracy and
per-class recall, then writes `ai_service/trained/<task>/model.onnx` and `meta.json`.

## 3. Use it
`pip install -r requirements.txt` (adds onnxruntime), then `python run.py`. Create a case with Specialty or Modality
containing one of the task's keywords (for example "Brain MRI") and run the AI analysis. Without a keyword match, the
case correctly shows "unavailable" rather than guessing. For the live site, commit the `ai_service/trained/` folder
(about 45 MB per model) and redeploy.

## Be honest about what this is
Scores on a Kaggle dataset do not mean clinical accuracy. Public sets often contain near-duplicate images, one hospital's
scanner, and no external test. The results panel already shows "research prototype" limits and the physician decides.
Keep it labelled that way, and do not use it on real patients.
