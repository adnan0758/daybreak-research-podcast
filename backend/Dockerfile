FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 podcast \
    && useradd --uid 10001 --gid podcast --no-create-home podcast \
    && mkdir -p /app/data \
    && chown podcast:podcast /app/data
COPY --chown=podcast:podcast backend/app /app/app
USER podcast
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

