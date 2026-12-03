import numpy as np
from PIL import Image
from keras.applications.mobilenet_v2 import preprocess_input
from keras.models import load_model

LABELS = ["EOSINOPHIL", "LYMPHOCYTE", "MONOCYTE", "NEUTROPHIL"]
model = load_model("hemato_model.h5")

for name in ["E1", "L1", "M1", "N1"]:
    img = Image.open(f"static/uploads/{name}.jpeg").convert("RGB").resize((224, 224), Image.NEAREST)
    arr = np.asarray(img, dtype=np.float32)[None]
    variants = {
        "/255": arr / 255.0,
        "mobilenet": preprocess_input(arr.copy()),
        "raw 0-255": arr,
    }
    preds = {k: LABELS[int(np.argmax(model.predict(v, verbose=0)))] for k, v in variants.items()}
    print(name, preds)