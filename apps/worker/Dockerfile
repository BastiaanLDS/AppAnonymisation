FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY apps/api/requirements.txt /tmp/api-requirements.txt
COPY apps/worker/requirements.txt /tmp/worker-requirements.txt
RUN pip install --no-cache-dir -r /tmp/api-requirements.txt -r /tmp/worker-requirements.txt

COPY apps/api /app
COPY apps/worker/worker /app/worker

CMD ["celery", "-A", "worker.celery_app:celery_app", "worker", "--beat", "--loglevel=INFO", "-Q", "documents", "--concurrency=1"]
