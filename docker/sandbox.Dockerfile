# Minimal image for the verification sandbox. Built automatically by DockerVerifier.
# Has httpx preinstalled so containers can run with `--network none` (no install at runtime).
FROM python:3.12-slim
RUN pip install --no-cache-dir "httpx>=0.27.0"
WORKDIR /work
