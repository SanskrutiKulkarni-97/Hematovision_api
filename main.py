import hashlib
import io
import logging
import os
import uuid
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import JSONResponse
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

import models
from auth import get_current_user
from auth_routes import router as auth_router
from database import Base, engine, get_db
from schemas import HistoryOut, JobOut, PredictionOut
from tasks import run_inference
from cache import get_cached_prediction
from rate_limit import rate_limited_user
from storage import save_image

ALLOWED_TYPES = {"image/jpeg": "jpg", "image/png": "png"}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB


logger = logging.getLogger("hematovision")

Base.metadata.create_all(bind=engine)
app = FastAPI(title="HematoVision API")
app.include_router(auth_router)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


def validate_image(image_bytes: bytes) -> None:
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            img.verify()
    except (UnidentifiedImageError, OSError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File is not a valid image")


def to_prediction_out(upload: models.Upload) -> PredictionOut:
    p = upload.prediction
    return PredictionOut(
        upload_id=upload.id,
        prediction_id=p.id,
        filename=upload.filename,
        prediction=p.predicted_class,
        confidence=p.confidence,
        probabilities=p.probabilities,
        created_at=p.created_at,
    )


def to_job_out(upload: models.Upload) -> JobOut:
    return JobOut(
        job_id=upload.id,
        status=upload.status,
        error=upload.error,
        result=to_prediction_out(upload) if upload.prediction else None,
    )


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/predict", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def predict(
    response: Response,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(rate_limited_user),
):
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Only JPEG or PNG images are allowed")

    image_bytes = file.file.read(MAX_FILE_SIZE + 1)
    if not image_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File is empty")
    if len(image_bytes) > MAX_FILE_SIZE:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="File is larger than 5 MB")
    validate_image(image_bytes)

    image_hash = hashlib.sha256(image_bytes).hexdigest()
    cached = get_cached_prediction(image_hash)

    ext = ALLOWED_TYPES[file.content_type]
    key = f"uploads/{current_user.id}/{uuid.uuid4().hex}.{ext}"
    storage_path = save_image(key, image_bytes, file.content_type)

    upload = models.Upload(
        user_id=current_user.id,
        filename=file.filename,
        image_hash=image_hash,
        storage_path=storage_path,
        status="done" if cached else "pending",
    )
    if cached:
        upload.prediction = models.Prediction(**cached)
    db.add(upload)
    db.commit()
    db.refresh(upload)

    if cached:
        response.status_code = status.HTTP_200_OK
        response.headers["X-Cache"] = "HIT"
        return to_job_out(upload)

    response.headers["X-Cache"] = "MISS"
    try:
        run_inference.delay(upload.id)
    except Exception:
        logger.exception("Could not queue job %s", upload.id)
        upload.status = "failed"
        upload.error = "Could not queue job"
        db.commit()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Prediction queue is unavailable, try again later")

    return to_job_out(upload)


@app.get("/jobs/{job_id}", response_model=JobOut)
def job_status(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    upload = db.get(models.Upload, job_id)
    if upload is None or upload.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return to_job_out(upload)


@app.get("/predictions", response_model=HistoryOut)
def prediction_history(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    total = db.scalar(
        select(func.count()).select_from(models.Upload).where(models.Upload.user_id == current_user.id)
    )
    uploads = db.scalars(
        select(models.Upload)
        .where(models.Upload.user_id == current_user.id)
        .options(selectinload(models.Upload.prediction))
        .order_by(models.Upload.created_at.desc(), models.Upload.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return HistoryOut(
        total=total,
        limit=limit,
        offset=offset,
        items=[to_prediction_out(u) for u in uploads if u.prediction],
    )


@app.get("/predictions/{upload_id}", response_model=PredictionOut)
def get_prediction(
    upload_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    upload = db.get(models.Upload, upload_id)
    if upload is None or upload.user_id != current_user.id or upload.prediction is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prediction not found")
    return to_prediction_out(upload)