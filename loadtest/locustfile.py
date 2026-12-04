"""
Load test for HematoVision.

MODE=miss -> every upload is a new image (cache MISS): upload -> queue -> worker -> TensorFlow
MODE=hit  -> the same image every time (cache HIT): answered straight from Redis
"""
import io
import os
import random
import time

from locust import HttpUser, between, events, task
from PIL import Image

MODE = os.getenv("MODE", "hit")
EMAIL = os.environ["LOCUST_EMAIL"]
PASSWORD = os.environ["LOCUST_PASSWORD"]
IMAGE_PATH = os.getenv("IMAGE_PATH", "static/uploads/L1.jpeg")

with open(IMAGE_PATH, "rb") as f:
    BASE_BYTES = f.read()
BASE_IMG = Image.open(io.BytesIO(BASE_BYTES)).convert("RGB")


def unique_image() -> bytes:
    """Same cell picture, but 1 random pixel changed, so the sha256 hash is new (forces a cache MISS)."""
    img = BASE_IMG.copy()
    x, y = random.randrange(img.width), random.randrange(img.height)
    img.putpixel((x, y), tuple(random.randrange(256) for _ in range(3)))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)
    return buf.getvalue()


def record(name: str, start: float, error: Exception | None = None):
    """Report a custom end-to-end timing to Locust's stats table."""
    events.request.fire(
        request_type="E2E",
        name=name,
        response_time=(time.perf_counter() - start) * 1000,
        response_length=0,
        exception=error,
        context={},
    )


class PredictUser(HttpUser):
    wait_time = between(0.5, 1.5)

    def on_start(self):
        r = self.client.post("/auth/login", data={"username": EMAIL, "password": PASSWORD})
        r.raise_for_status()
        self.client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

    @task
    def predict(self):
        data = unique_image() if MODE == "miss" else BASE_BYTES
        start = time.perf_counter()

        with self.client.post(
            "/predict", files={"file": ("cell.jpg", data, "image/jpeg")},
            name="/predict", catch_response=True,
        ) as r:
            if r.status_code not in (200, 202):
                r.failure(f"{r.status_code}: {r.text[:100]}")
                return
            r.success()
            body = r.json()

        if r.status_code == 200:  # cache HIT: answer came back immediately
            record("predict HIT", start)
            return

        # cache MISS: poll the job until the worker finishes
        job_id = body["job_id"]
        while time.perf_counter() - start < 120:
            j = self.client.get(f"/jobs/{job_id}", name="/jobs/[id]").json()
            if j["status"] == "done":
                record("predict MISS", start)
                return
            if j["status"] == "failed":
                record("predict MISS", start, Exception(j.get("error") or "job failed"))
                return
            time.sleep(0.25)
        record("predict MISS", start, Exception("timeout after 120s"))
