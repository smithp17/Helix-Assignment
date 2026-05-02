FROM python:3.11-slim

WORKDIR /app

# Install dependencies before copying source so Docker layer cache is reused
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY app/ ./app/
COPY docs/ ./docs/
COPY eval/ ./eval/

# Create persistent data directory (volume mount point)
RUN mkdir -p /app/data

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
