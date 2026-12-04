# HematoVision API

[![CI/CD](https://github.com/SanskrutiKulkarni-97/Hematovision_api/actions/workflows/ci.yml/badge.svg)](https://github.com/SanskrutiKulkarni-97/Hematovision_api/actions/workflows/ci.yml)

A production-style backend that serves a **MobileNetV2 white-blood-cell classifier** (eosinophil, lymphocyte, monocyte, neutrophil). Users sign up, upload a blood-smear image, and get a prediction. Inference runs in a background worker, repeat images are answered from a Redis cache, and every push to `main` is tested and deployed to AWS automatically.

**Live API docs:** http://54.79.182.23:8000/docs (may be offline when the EC2 instance is stopped to save costs)

## Architecture

```mermaid
flowchart LR
    C[Client] -->|JWT + image| API[FastAPI]
    API -->|sha256 lookup| R[(Redis)]
    API -->|store image| S3[(Amazon S3)]
    API -->|upload + job row| PG[(PostgreSQL)]
    API -->|enqueue job| R
    R --> W[Celery worker<br/>TensorFlow MobileNetV2]
    W -->|read image + model| S3
    W -->|save prediction| PG
    W -->|cache result| R
```

```mermaid
flowchart LR
    P[git push main] --> T[GitHub Actions<br/>pytest]
    T --> B[Docker build]
    B --> E[(Amazon ECR)]
    E --> S[SSM Run Command]
    S --> EC2[EC2: docker compose<br/>pull + up]
```

## Request flow

1. `POST /predict` checks the JWT, applies the per-user rate limit, and validates the file (JPEG/PNG, up to 5 MB, must decode as an image).
2. The image's **sha256 hash** is looked up in Redis. On a hit, the cached prediction comes back immediately with `200` and `X-Cache: HIT`.
3. On a miss, the image is stored in S3, an upload row is created in Postgres, and a Celery job is queued. The API answers `202` with a `job_id`.
4. The worker loads the model (downloaded from S3 on first use), runs inference, saves the prediction and caches it for 7 days.
5. The client polls `GET /jobs/{job_id}` until `status` is `done`.

## Benchmarks

Locust, 3 concurrent users for 60 s, run **on the EC2 host** (t3.small, 1 Celery worker) so network latency is excluded. End-to-end time covers upload to finished result, including polling.

| Scenario | Median | p95 | Requests | Failures |
|---|---|---|---|---|
| Cache **MISS** (real inference, end to end) | 310 ms | 630 ms | 113 | 0 |
| Cache **HIT** (Redis) | 42 ms | 52 ms | 168 | 0 |
| `POST /predict` accept (202) | 48 ms | 84 ms | 114 | 0 |

The cache cuts median latency by about **7x** and p95 by about **12x** for repeat images. The first job after a deploy takes about 9 s (cold start: model download from S3 and TensorFlow load).

From a client in India hitting the Sydney region, 20 users for 60 s: **12.2 req/s on cache hits, 0 failures in 1,350 requests** (p50 500 ms, mostly network round trip).

Reproduce: `loadtest/locustfile.py` (`MODE=miss` or `MODE=hit`).

## Tech stack

| Area | Tools |
|---|---|
| API | FastAPI, Pydantic, Uvicorn |
| Auth | JWT (PyJWT, HS256), Argon2 password hashing (pwdlib) |
| Data | PostgreSQL 16, SQLAlchemy 2.0 |
| Async inference | Celery + Redis broker |
| Caching / rate limit | Redis (cache-aside by image hash; fixed-window 10 req/min per user) |
| ML | TensorFlow / Keras MobileNetV2 |
| Storage | Amazon S3 (images + model), local disk for dev |
| Tests | pytest, fakeredis, SQLite (27 tests) |
| Infra | Docker, Docker Compose, AWS EC2, ECR, IAM roles, SSM |
| CI/CD | GitHub Actions |

## API

| Method | Path | Description |
|---|---|---|
| POST | `/auth/signup` | Create an account |
| POST | `/auth/login` | Get a JWT (OAuth2 password form) |
| GET | `/auth/me` | Current user |
| POST | `/predict` | Upload an image: `200` cached result or `202` job |
| GET | `/jobs/{job_id}` | Job status and result |
| GET | `/predictions` | Your prediction history (paginated) |
| GET | `/predictions/{id}` | One prediction |
| GET | `/health` | Health check |

## Run locally

```bash
# 1. create .env (see variables below)
# 2. start everything
docker compose up -d --build
# API docs at http://localhost:8000/docs
```

| Variable | Example |
|---|---|
| `SECRET_KEY` | a long random string |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` |
| `RATE_LIMIT_PER_MINUTE` | `10` |
| `STORAGE_BACKEND` | `local` or `s3` |
| `S3_BUCKET` / `AWS_REGION` | your bucket / region (when using S3) |

`DATABASE_URL` and `REDIS_URL` are set by `docker-compose.yml`. With S3, credentials come from the standard AWS chain (on EC2, the instance role, so no keys are stored on the server).

### Tests

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -v
```

Tests use SQLite, fakeredis and a fake task queue, so they need no Postgres, Redis, AWS or TensorFlow model.

## CI/CD

`.github/workflows/ci.yml`:

- **Every push and pull request:** run the test suite.
- **Push to `main` (after tests pass):**
  1. Build the Docker image with layer caching.
  2. Push it to ECR, tagged `latest` and with the commit SHA.
  3. Use **AWS SSM Run Command** to `git pull` on the EC2 instance and run `scripts/deploy.sh` (`docker compose pull` + `up -d`).

There is no SSH from CI and no open deploy port. The deploy IAM user can only push to this one ECR repository and send commands to this one instance.

## Model notes

- The model is a MobileNetV2 transfer-learning classifier. It reached **93.8% validation accuracy as reported during training**.
- Inputs are resized to 224x224 and scaled to [-1, 1] (MobileNetV2 preprocessing).
- This is a learning project, **not a medical device**.
