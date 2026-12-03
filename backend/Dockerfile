# API, arq worker and data pipeline share this image.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 RAINFALL_DATA_DIR=/app/data
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app/backend
COPY backend/pyproject.toml ./
COPY backend/rainfall ./rainfall
COPY backend/bin ./bin
RUN uv pip install --system --no-cache -e .
COPY docs /app/docs
EXPOSE 8000
CMD ["uvicorn", "rainfall.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
