Trained models live here, one folder per task, created by `python tools/train_model.py`:

    ai_service/trained/<task>/model.onnx
    ai_service/trained/<task>/meta.json     (labels, keywords, version, validation metrics)

The AI service loads every folder it finds at startup. No folder = the app keeps saying "model not available".
