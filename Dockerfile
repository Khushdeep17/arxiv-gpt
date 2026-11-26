# Stage 1: Build React frontend from source
FROM node:20-alpine AS frontend-builder

WORKDIR /app/frontend

# Install dependencies using pinned lockfile for reproducibility
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

# Copy frontend source and configuration files
COPY frontend/public ./public
COPY frontend/src ./src
COPY frontend/tailwind.config.js frontend/postcss.config.js ./

# Compile production bundle
ENV CI=true
RUN npm run build


# Stage 2: Build Python wheels (keeps build-essential out of final runtime image)
FROM python:3.10-slim AS python-builder

WORKDIR /wheels

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt .
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt


# Stage 3: Production Python runtime
FROM python:3.10-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Install Python dependencies from pre-built wheels without shipping compilers
COPY --from=python-builder /wheels /wheels
COPY backend/requirements.txt .
RUN pip install --no-cache-dir --no-index --find-links=/wheels -r requirements.txt \
    && rm -rf /wheels requirements.txt

# Copy backend application source
COPY backend/app ./app

# Copy database migration configuration and scripts
COPY backend/alembic ./alembic
COPY backend/alembic.ini .

# Clean any stale pre-packaged static assets and copy compiled frontend from stage 1
RUN rm -rf ./app/static
COPY --from=frontend-builder /app/frontend/build ./app/static

# Run as non-root user with writable ephemeral directories
RUN addgroup --system app && adduser --system --ingroup app app \
    && mkdir -p data logs \
    && chown -R app:app /app

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8000\")}/health', timeout=3)"]

# Standardized application startup: auto-migrate database schema on startup then launch uvicorn
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
