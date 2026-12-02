from sqlalchemy import select

import models
from database import SessionLocal


def test_signup_creates_user(client):
    r = client.post("/auth/signup", json={"email": "New@Example.com", "password": "password123"})
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "new@example.com"
    assert "password" not in body
    assert "hashed_password" not in body


def test_password_is_stored_hashed(client):
    client.post("/auth/signup", json={"email": "a@example.com", "password": "password123"})
    with SessionLocal() as db:
        user = db.scalar(select(models.User))
    assert user.hashed_password != "password123"
    assert user.hashed_password.startswith("$argon2")


def test_signup_duplicate_email_returns_409(client):
    payload = {"email": "a@example.com", "password": "password123"}
    client.post("/auth/signup", json=payload)
    r = client.post("/auth/signup", json=payload)
    assert r.status_code == 409


def test_signup_rejects_short_password(client):
    r = client.post("/auth/signup", json={"email": "a@example.com", "password": "short"})
    assert r.status_code == 422


def test_signup_rejects_invalid_email(client):
    r = client.post("/auth/signup", json={"email": "not-an-email", "password": "password123"})
    assert r.status_code == 422


def test_login_returns_token(client):
    client.post("/auth/signup", json={"email": "a@example.com", "password": "password123"})
    r = client.post("/auth/login", data={"username": "a@example.com", "password": "password123"})
    assert r.status_code == 200
    assert r.json()["token_type"] == "bearer"
    assert r.json()["access_token"]


def test_login_wrong_password_returns_401(client):
    client.post("/auth/signup", json={"email": "a@example.com", "password": "password123"})
    r = client.post("/auth/login", data={"username": "a@example.com", "password": "wrongpass1"})
    assert r.status_code == 401


def test_login_unknown_email_returns_401(client):
    r = client.post("/auth/login", data={"username": "nobody@example.com", "password": "password123"})
    assert r.status_code == 401


def test_me_requires_token(client):
    assert client.get("/auth/me").status_code == 401


def test_me_rejects_bad_token(client):
    r = client.get("/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert r.status_code == 401


def test_me_returns_current_user(client, auth_headers):
    r = client.get("/auth/me", headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["email"] == "test@example.com"