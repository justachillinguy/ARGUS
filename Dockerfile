FROM node:22-alpine AS frontend-build
WORKDIR /src/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/requirements.txt backend/requirements-postgres.txt backend/requirements.lock /app/backend/
RUN pip install --no-cache-dir --require-hashes -r /app/backend/requirements.lock
COPY backend/ /app/backend/
COPY --from=frontend-build /src/frontend/dist /app/frontend/dist
WORKDIR /app/backend
RUN useradd --system --uid 10001 --create-home argus \
    && mkdir -p /app/backend/data \
    && chown -R argus:argus /app/backend/data
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8000/api/health', headers={'Host': 'localhost'}), timeout=3)" || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
