# The customer lookup's API in Docker (docker-compose.yml, service api). Built from the repo root:
#   docker compose up -d --build
# Only requirements-api.txt, common/ and api/ go into the image; .dockerignore keeps .env and data/
# out of the build in any case. Runs as an ordinary user, not root.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY requirements-api.txt ./
RUN pip install -r requirements-api.txt
COPY common/ common/
COPY api/ api/
RUN useradd --system --uid 10001 --no-create-home lookup
USER lookup

EXPOSE 8000
CMD ["python", "-m", "api"]
