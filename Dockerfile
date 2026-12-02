# syntax=docker/dockerfile:1

# ---- build stage: install dependencies into a virtualenv ----
# Alpine: 102 MB final image vs 217 MB on python:3.12-slim-bookworm.
# Every dependency ships a musllinux wheel (psycopg[binary] bundles libpq),
# so nothing is compiled and no build tools are needed.
FROM python:3.12-alpine3.21 AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

COPY requirements.txt .
RUN pip install -r requirements.txt \
 # pip/setuptools are only needed to install; drop them from the runtime venv
 && pip uninstall -y pip setuptools \
 && find /opt/venv -name '__pycache__' -prune -exec rm -rf {} +

# ---- runtime stage: only the venv and the app code, run as non-root ----
FROM python:3.12-alpine3.21

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH

# tzdata so the shop's local time (TZ env var) is honoured for "no booking in the past"
RUN apk add --no-cache tzdata \
 && adduser -S -u 10001 -H -s /sbin/nologin app

WORKDIR /srv
COPY --from=builder /opt/venv /opt/venv
COPY app ./app

USER 10001
EXPOSE 8000

# Used by docker / compose; Kubernetes uses its own probes on the same endpoint.
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
