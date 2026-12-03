import json
import os
from typing import Optional

import redis
from dotenv import load_dotenv

load_dotenv()
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
MODEL_VERSION = "v2"
CACHE_TTL_SECONDS = 7 * 24 * 60 * 60  # 7 days

redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)


def cache_key(image_hash: str) -> str:
    return f"pred:{MODEL_VERSION}:{image_hash}"


def get_cached_prediction(image_hash: str) -> Optional[dict]:
    try:
        raw = redis_client.get(cache_key(image_hash))
    except redis.RedisError:
        return None
    return json.loads(raw) if raw else None


def set_cached_prediction(image_hash: str, data: dict) -> None:
    try:
        redis_client.set(cache_key(image_hash), json.dumps(data), ex=CACHE_TTL_SECONDS)
    except redis.RedisError:
        pass