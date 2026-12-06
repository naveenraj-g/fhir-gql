dev:
    uv run uvicorn app.main:app --port 8005 --reload

# ── Container image (deployment) ──────────────────────────────────────────────
IMAGE := "ghcr.io/naveenraj-g/hms-gql"
TAG := "latest"

# Build the production image locally.
docker-build:
    docker build -t {{IMAGE}}:{{TAG}} .

# Push it to ghcr.io (docker login ghcr.io first, with a token that can write packages).
docker-push: docker-build
    docker push {{IMAGE}}:{{TAG}}
