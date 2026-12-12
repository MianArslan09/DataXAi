# Multi-stage build: compile deps in "builder", ship a lean runtime image.
# Python is pinned to the owner's verified Windows version (3.12.10), and packages to
# requirements/docker-constraints.txt, because the ETL refuses to resume a file binding
# under a different Python, pandas, numpy or openpyxl version.
FROM python:3.12.10-slim AS builder

WORKDIR /app
ENV PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements/ requirements/
RUN pip install --upgrade pip \
    && pip wheel --wheel-dir /wheels -r requirements/prod.txt -c requirements/docker-constraints.txt

FROM python:3.12.10-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 dataxai

COPY --from=builder /wheels /wheels
COPY requirements/ requirements/
RUN pip install --no-cache-dir --no-index --find-links=/wheels -r requirements/prod.txt \
    -c requirements/docker-constraints.txt \
    && rm -rf /wheels

COPY . .
# Private ETL folders sit outside the code folder. A new named volume mounted on them
# copies this owner (uid 1000) and mode 0700, which the ETL snapshot store requires.
RUN mkdir -p /app/staticfiles && chown -R dataxai:dataxai /app \
    && mkdir -p /data/snapshots /data/activation /data/uploads \
    && chown dataxai:dataxai /data/snapshots /data/activation \
    && chmod 0700 /data/snapshots /data/activation

USER dataxai
EXPOSE 8000

CMD ["gunicorn", "config.asgi:application", "-k", "uvicorn.workers.UvicornWorker", "-b", "0.0.0.0:8000"]
