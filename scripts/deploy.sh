#!/usr/bin/env bash
# Runs ON the EC2 server. GitHub Actions calls it through SSM after pushing a new image.
set -euo pipefail
cd /home/ubuntu/Hematovision_api

REGISTRY=394123064875.dkr.ecr.ap-southeast-2.amazonaws.com

aws ecr get-login-password --region ap-southeast-2 | docker login --username AWS --password-stdin "$REGISTRY"

docker compose pull api worker
docker compose up -d --no-build
docker image prune -f
docker compose ps
