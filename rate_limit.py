import os
import time

import redis
from fastapi import Depends, HTTPException, status

import models
from auth import get_current_user
from cache import redis_client

RATE_LIMIT = int(os.getenv("RATE_LIMIT_PER_MINUTE", "10"))
WINDOW_SECONDS = 60


def check_rate_limit(user_id: int):
    now = int(time.time())
    window = now // WINDOW_SECONDS
    key = f"rate:{user_id}:{window}"
    try:
        pipe = redis_client.pipeline()
        pipe.incr(key)
        pipe.expire(key, WINDOW_SECONDS)
        count, _ = pipe.execute()
    except redis.RedisError:
        return True, 0
    retry_after = WINDOW_SECONDS - (now % WINDOW_SECONDS)
    return count <= RATE_LIMIT, retry_after


def rate_limited_user(current_user: models.User = Depends(get_current_user)) -> models.User:
    allowed, retry_after = check_rate_limit(current_user.id)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests, slow down",
            headers={"Retry-After": str(retry_after)},
        )
    return current_user