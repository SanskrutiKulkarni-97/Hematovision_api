import io
import logging
import os

import numpy as np
from PIL import Image

from storage import S3_BUCKET, s3

MODEL_PATH = os.getenv("MODEL_PATH", "hemato_model.h5")
MODEL_S3_KEY = os.getenv("MODEL_S3_KEY", "models/hemato_model.h5")
IMG_SIZE = (224, 224)
CLASS_LABELS = ["EOSINOPHIL", "LYMPHOCYTE", "MONOCYTE", "NEUTROPHIL"]

logger = logging.getLogger(__name__)
_model = None


def ensure_model_file() -> None:
    if os.path.exists(MODEL_PATH):
        return
    if not S3_BUCKET:
        raise RuntimeError(f"{MODEL_PATH} not found and S3_BUCKET is not set")
    logger.info("Downloading model from s3://%s/%s", S3_BUCKET, MODEL_S3_KEY)
    s3().download_file(S3_BUCKET, MODEL_S3_KEY, MODEL_PATH)


def get_model():
    global _model
    if _model is None:
        ensure_model_file()
        from tensorflow.keras.models import load_model
        _model = load_model(MODEL_PATH)
    return _model


def preprocess(image_bytes: bytes) -> np.ndarray:
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    img = img.resize(IMG_SIZE, Image.NEAREST)
    arr = np.asarray(img, dtype=np.float32) / 127.5 - 1.0  # MobileNetV2 scaling: pixels to [-1, 1]
    return np.expand_dims(arr, axis=0)


def predict_image(image_bytes: bytes):
    probs = get_model().predict(preprocess(image_bytes), verbose=0)[0]
    idx = int(np.argmax(probs))
    probabilities = {label: round(float(p), 4) for label, p in zip(CLASS_LABELS, probs)}
    return CLASS_LABELS[idx], round(float(probs[idx]), 4), probabilities