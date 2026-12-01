FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 podcast \
    && useradd --uid 10001 --gid podcast --no-create-home podcast \
    && mkdir -p /data /app/data \
    && chown -R podcast:podcast /data /app

COPY --chown=podcast:podcast app /app/app
COPY --chown=podcast:podcast supervisord.conf /etc/supervisord.conf

USER podcast

EXPOSE 8000

CMD ["supervisord", "-c", "/etc/supervisord.conf"]
