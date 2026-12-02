import os

import boto3
from dotenv import load_dotenv

load_dotenv()
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local")  # "local" or "s3"
S3_BUCKET = os.getenv("S3_BUCKET")
AWS_REGION = os.getenv("AWS_REGION", "ap-southeast-2")
LOCAL_DIR = os.getenv("STORAGE_DIR", "storage")

_s3_client = None


def s3():
    global _s3_client
    if _s3_client is None:
        _s3_client = boto3.client("s3", region_name=AWS_REGION)
    return _s3_client


def save_image(key: str, data: bytes, content_type: str) -> str:
    if STORAGE_BACKEND == "s3":
        s3().put_object(Bucket=S3_BUCKET, Key=key, Body=data, ContentType=content_type)
        return f"s3://{S3_BUCKET}/{key}"

    path = os.path.join(LOCAL_DIR, key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


def load_image(storage_path: str) -> bytes:
    if storage_path.startswith("s3://"):
        bucket, key = storage_path[len("s3://"):].split("/", 1)
        return s3().get_object(Bucket=bucket, Key=key)["Body"].read()

    with open(storage_path, "rb") as f:
        return f.read()