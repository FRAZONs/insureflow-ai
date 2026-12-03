# Build context: repository root (needs libs/insureflow-common).
FROM python:3.15-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY libs/insureflow-common ./insureflow-common
COPY ai-agent/requirements.txt .
RUN pip wheel --wheel-dir /wheels -r requirements.txt ./insureflow-common

FROM python:3.15-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FLASK_APP=wsgi.py PORT=5007
# Security updates for the base image's OS packages (Trivy gate, M10).
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN groupadd --system app && useradd --system --gid app --home-dir /app --no-create-home app
WORKDIR /app
COPY --from=builder /wheels /wheels
# pip is not needed at runtime; removing it also removes its vendored urllib3/msgpack/pkg_resources (Trivy, M10).
RUN pip install --no-index --find-links /wheels /wheels/*.whl && rm -rf /wheels \
    && python -m pip uninstall -y pip
COPY --chown=app:app ai-agent/agent.py ai-agent/wsgi.py ./
COPY --chown=app:app ai-agent/app ./app
COPY --chown=app:app ai-agent/harness ./harness
COPY --chown=app:app ai-agent/tools ./tools
COPY --chown=app:app ai-agent/providers ./providers
COPY --chown=app:app ai-agent/prompts ./prompts
COPY --chown=app:app ai-agent/rag ./rag
COPY --chown=app:app ai-agent/review ./review
COPY --chown=app:app ai-agent/migrations ./migrations
USER app
EXPOSE 5007
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5007/health/live', timeout=2)" || exit 1
CMD ["gunicorn", "--bind", "0.0.0.0:5007", "--workers", "2", "--threads", "8", "--worker-class", "gthread", "--timeout", "120", "wsgi:app"]

