from typing import Optional
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"

class PredictionOut(BaseModel):
    upload_id: int
    prediction_id: int
    filename: str
    prediction: str
    confidence: float
    probabilities: dict[str, float]
    created_at: datetime


class HistoryOut(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[PredictionOut]

class JobOut(BaseModel):
    job_id: int
    status: str
    error: Optional[str] = None
    result: Optional[PredictionOut] = None