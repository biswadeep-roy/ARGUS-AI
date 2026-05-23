# Optional Docker fallback for the ArgusAI GitHub Action.
#
# The canonical action entry is the composite `action.yml` in this directory,
# which runs on any GitHub-hosted runner that has Python. This Dockerfile is a
# fallback for self-hosted runners without Python.
#
# IMPORTANT: build context must be the repository root (not this folder), e.g.
#
#   docker build -f action/Dockerfile -t argus-ai/action:latest .
#
# Use the alternative action.yml (action/action.docker.yml) if you want to
# wire this in as a "docker" action.
#
# syntax=docker/dockerfile:1.7

FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    git build-essential libpq-dev curl && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /opt/argus

# Build context is the repo root — paths below are relative to that.
COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --upgrade pip && pip install -e ".[frontend]" && pip install semgrep

COPY action/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]