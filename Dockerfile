# ==============================================================================
# Stage 1: Builder - installs Python dependencies into an isolated virtualenv
# ==============================================================================
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# ==============================================================================
# Stage 2: Runtime - slim production image with Gunicorn & non-root user
# ==============================================================================
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    FLASK_ENV=production \
    PORT=5000

WORKDIR /app

# Install CA certificates (needed for SSL PostgreSQL hosts like Neon/Render)
# and create a non-root user for better container security
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system foodshare \
    && useradd --system --gid foodshare --create-home foodshare

# Copy pre-installed virtual environment from the builder stage
COPY --from=builder /opt/venv /opt/venv

# Copy application code
COPY app ./app
COPY run.py .

# Ensure upload and instance directories exist and belong to the non-root user
RUN mkdir -p /app/app/static/uploads /app/instance \
    && chown -R foodshare:foodshare /app

USER foodshare

EXPOSE 5000

# Container healthcheck hitting Flask /health endpoint on configured PORT
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"5000\")}/health')" || exit 1

# Single worker with 4 threads keeps in-memory Prometheus metrics consistent
# Uses ${PORT:-5000} so Render/cloud platforms and local Docker Compose both work
CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 4 --access-logfile - run:app"]
