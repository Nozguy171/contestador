FROM python:3.12.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 18763

CMD ["gunicorn", "--bind", "0.0.0.0:18763", "--worker-class", "gevent", "--workers", "1", "--graceful-timeout", "500", "--access-logfile", "-", "--error-logfile", "-", "--log-level", "info", "wsgi:app"]
