# Build context: repository root (needs libs/insureflow-common).
FROM python:3.15-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY libs/insureflow-common ./insureflow-common
COPY services/customer-service/requirements.txt .
# [azure] extra: Azure Blob Storage SDK for STORAGE_BACKEND=azure_blob (ADR-20).
RUN pip wheel --wheel-dir /wheels -r requirements.txt "./insureflow-common[azure]"

FROM python:3.15-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FLASK_APP=wsgi.py PORT=5002 STORAGE_BACKEND=local STORAGE_LOCAL_ROOT=/data/uploads
# Security updates for the base image's OS packages (Trivy gate, M10).
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN groupadd --system app && useradd --system --gid app --home-dir /app --no-create-home app \
    && mkdir -p /data/uploads && chown -R app:app /data/uploads
WORKDIR /app
COPY --from=builder /wheels /wheels
# pip is not needed at runtime; removing it also removes its vendored urllib3/msgpack/pkg_resources (Trivy, M10).
RUN pip install --no-index --find-links /wheels /wheels/*.whl && rm -rf /wheels \
    && python -m pip uninstall -y pip
COPY --chown=app:app services/customer-service/app ./app
COPY --chown=app:app services/customer-service/migrations ./migrations
COPY --chown=app:app services/customer-service/wsgi.py .
USER app
# KYC documents; mount a named volume here so uploads survive container restarts.
VOLUME ["/data/uploads"]
EXPOSE 5002
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5002/health/live', timeout=2)" || exit 1
CMD ["gunicorn", "--bind", "0.0.0.0:5002", "--workers", "2", "--threads", "4", "--worker-class", "gthread", "--timeout", "30", "wsgi:app"]
