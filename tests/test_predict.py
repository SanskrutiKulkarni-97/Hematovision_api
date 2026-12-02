import hashlib

import pytest

import cache
import tasks


def test_predict_requires_login(upload, make_png):
    assert upload({}, make_png()).status_code == 401


def test_predict_queues_job(upload, auth_headers, make_png, queued):
    r = upload(auth_headers, make_png())
    assert r.status_code == 202
    assert r.headers["x-cache"] == "MISS"
    body = r.json()
    assert body["status"] == "pending"
    assert body["result"] is None
    assert queued == [body["job_id"]]


def test_predict_rejects_wrong_file_type(upload, auth_headers):
    r = upload(auth_headers, b"hello", content_type="text/plain", name="notes.txt")
    assert r.status_code == 415


def test_predict_rejects_fake_image(upload, auth_headers):
    r = upload(auth_headers, b"this is not really a png")
    assert r.status_code == 400


def test_predict_rejects_empty_file(upload, auth_headers):
    r = upload(auth_headers, b"")
    assert r.status_code == 400


def test_cache_hit_skips_queue(upload, auth_headers, make_png, queued):
    img = make_png()
    cache.set_cached_prediction(hashlib.sha256(img).hexdigest(), {
        "predicted_class": "LYMPHOCYTE",
        "confidence": 0.91,
        "probabilities": {"EOSINOPHIL": 0.03, "LYMPHOCYTE": 0.91, "MONOCYTE": 0.04, "NEUTROPHIL": 0.02},
    })
    r = upload(auth_headers, img)
    assert r.status_code == 200
    assert r.headers["x-cache"] == "HIT"
    assert r.json()["status"] == "done"
    assert r.json()["result"]["prediction"] == "LYMPHOCYTE"
    assert queued == []


def test_worker_completes_job_and_fills_cache(client, upload, auth_headers, make_png, monkeypatch):
    probs = {"EOSINOPHIL": 0.04, "LYMPHOCYTE": 0.05, "MONOCYTE": 0.88, "NEUTROPHIL": 0.03}
    monkeypatch.setattr(tasks, "predict_image", lambda image_bytes: ("MONOCYTE", 0.88, probs))
    img = make_png()
    job_id = upload(auth_headers, img).json()["job_id"]

    tasks.run_inference(job_id)

    body = client.get(f"/jobs/{job_id}", headers=auth_headers).json()
    assert body["status"] == "done"
    assert body["result"]["prediction"] == "MONOCYTE"
    assert cache.get_cached_prediction(hashlib.sha256(img).hexdigest())["predicted_class"] == "MONOCYTE"


def test_worker_marks_job_failed_on_error(client, upload, auth_headers, make_png, monkeypatch):
    def broken_model(image_bytes):
        raise ValueError("model exploded")

    monkeypatch.setattr(tasks, "predict_image", broken_model)
    job_id = upload(auth_headers, make_png()).json()["job_id"]

    with pytest.raises(ValueError):
        tasks.run_inference(job_id)

    body = client.get(f"/jobs/{job_id}", headers=auth_headers).json()
    assert body["status"] == "failed"
    assert body["error"] == "model exploded"


def test_job_of_other_user_returns_404(client, upload, login_as, make_png):
    owner = login_as("owner@example.com")
    stranger = login_as("stranger@example.com")
    job_id = upload(owner, make_png()).json()["job_id"]
    assert client.get(f"/jobs/{job_id}", headers=stranger).status_code == 404


def test_rate_limit_blocks_after_limit(upload, auth_headers, make_png):
    img = make_png()
    responses = [upload(auth_headers, img) for _ in range(6)]
    assert [r.status_code for r in responses] == [202] * 5 + [429]
    assert "retry-after" in responses[-1].headers