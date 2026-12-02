import models
from storage import load_image
from celery_app import celery_app
from database import SessionLocal
from ml import predict_image
from cache import set_cached_prediction

@celery_app.task(name="run_inference")
def run_inference(upload_id: int):
    db = SessionLocal()
    try:
        upload = db.get(models.Upload, upload_id)
        if upload is None:
            return

        upload.status = "processing"
        db.commit()

        image_bytes = load_image(upload.storage_path)

        label, confidence, probabilities = predict_image(image_bytes)

        upload.prediction = models.Prediction(
            predicted_class=label,
            confidence=confidence,
            probabilities=probabilities,
        )
        upload.status = "done"
        db.commit()
        set_cached_prediction(upload.image_hash, {
            "predicted_class": label,
            "confidence": confidence,
            "probabilities": probabilities,
        })
    except Exception as exc:
        db.rollback()
        upload = db.get(models.Upload, upload_id)
        if upload is not None:
            upload.status = "failed"
            upload.error = str(exc)[:255]
            db.commit()
        raise
    finally:
        db.close()