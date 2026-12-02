import hashlib
import io
import os

os.environ["DATABASE_URL"] = "sqlite:///./test.db"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-at-least-32-bytes-long"
os.environ["RATE_LIMIT_PER_MINUTE"] = "5"
os.environ["STORAGE_BACKEND"] = "local"

import fakeredis
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import cache
import storage
import main
import rate_limit
from database import Base, engine

FAKE_RESULT = {
    "predicted_class": "LYMPHOCYTE",
    "confidence": 0.91,
    "probabilities": {"EOSINOPHIL": 0.03, "LYMPHOCYTE": 0.91, "MONOCYTE": 0.04, "NEUTROPHIL": 0.02},
}


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    fake = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(cache, "redis_client", fake)
    monkeypatch.setattr(rate_limit, "redis_client", fake)
    return fake


@pytest.fixture(autouse=True)
def tmp_storage(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "STORAGE_BACKEND", "local")
    monkeypatch.setattr(storage, "LOCAL_DIR", str(tmp_path))

@pytest.fixture(autouse=True)
def queued(monkeypatch):
    calls = []

    class FakeTask:
        @staticmethod
        def delay(upload_id):
            calls.append(upload_id)

    monkeypatch.setattr(main, "run_inference", FakeTask)
    return calls


@pytest.fixture
def client():
    return TestClient(main.app)


@pytest.fixture
def login_as(client):
    def _login(email, password="password123"):
        client.post("/auth/signup", json={"email": email, "password": password})
        r = client.post("/auth/login", data={"username": email, "password": password})
        return {"Authorization": f"Bearer {r.json()['access_token']}"}
    return _login


@pytest.fixture
def auth_headers(login_as):
    return login_as("test@example.com")


@pytest.fixture
def make_png():
    def _make(color=(255, 0, 0)):
        buf = io.BytesIO()
        Image.new("RGB", (32, 32), color).save(buf, format="PNG")
        return buf.getvalue()
    return _make


@pytest.fixture
def upload(client):
    def _upload(headers, data, content_type="image/png", name="cell.png"):
        return client.post("/predict", headers=headers, files={"file": (name, data, content_type)})
    return _upload


@pytest.fixture
def done_prediction(upload, make_png):
    def _done(headers, color=(255, 0, 0)):
        img = make_png(color)
        cache.set_cached_prediction(hashlib.sha256(img).hexdigest(), FAKE_RESULT)
        return upload(headers, img).json()
    return _done