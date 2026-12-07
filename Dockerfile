FROM node:22-alpine AS frontend-build
WORKDIR /src/frontend
COPY frontend/package*.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/requirements.txt backend/requirements-postgres.txt /app/backend/
RUN pip install --no-cache-dir -r /app/backend/requirements-postgres.txt
COPY backend/ /app/backend/
COPY --from=frontend-build /src/frontend/dist /app/frontend/dist
WORKDIR /app/backend
RUN mkdir -p /app/backend/data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
