# syntax=docker/dockerfile:1.7
# COMSC4 (Django) for docker compose.
# Runtime data lives in the /app/data volume; see deploy/README.md.

FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DJANGO_SETTINGS_MODULE=deploy.settings \
    DATA_DIR=/app/data \
    TZ=Asia/Bangkok

WORKDIR /app

COPY requirements.txt /tmp/requirements-app.txt
COPY deploy/requirements.txt /tmp/requirements-deploy.txt
RUN pip install -r /tmp/requirements-app.txt -r /tmp/requirements-deploy.txt

COPY . .

# The key here only lets settings load during the build; it is not kept.
RUN DJANGO_SECRET_KEY=collectstatic-only python manage.py collectstatic --noinput \
    && chmod +x deploy/entrypoint.sh

# Same port as the previous image, so the APISIX upstream stays the same.
EXPOSE 8888

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8888/', headers={'X-Forwarded-Proto': 'https'}), timeout=8)"]

# waitress exits cleanly on SIGINT; as PID 1 it would ignore SIGTERM.
STOPSIGNAL SIGINT

ENTRYPOINT ["/app/deploy/entrypoint.sh"]
# Only APISIX reaches the container: trust its X-Forwarded-Proto (HTTPS) and
# its X-Forwarded-For hop. Without this, waitress drops those headers.
CMD ["waitress-serve", "--listen=0.0.0.0:8888", \
     "--threads=32", "--connection-limit=500", "--channel-timeout=60", \
     "--trusted-proxy=*", "--trusted-proxy-count=1", \
     "--trusted-proxy-headers=x-forwarded-for x-forwarded-proto", \
     "comsc4.wsgi:application"]
