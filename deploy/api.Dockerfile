# The API. One image also runs the database set-up (compose.yaml, "setup").
FROM python:3.12-slim-trixie
# pg_dump for the backups; Debian 13 has version 17, the same as the database
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/*
COPY services/api/requirements.txt /tmp/requirements.txt
RUN grep -v -E "^(pytest|httpx)" /tmp/requirements.txt > /tmp/run.txt \
    && pip install --no-cache-dir -r /tmp/run.txt opencv-python-headless
RUN useradd --create-home --uid 10001 ivvsp && mkdir -p /data/media /data/backups /data/models && chown -R ivvsp /data
WORKDIR /srv/services/api
COPY services/api .
USER ivvsp
ENV PYTHONUNBUFFERED=1 IVVSP_MEDIA_DIR=/data/media IVVSP_BACKUP_DIR=/data/backups HF_HOME=/data/models
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s CMD python -c "import urllib.request as u; u.build_opener(u.ProxyHandler({})).open('http://127.0.0.1:8080/api/v1/system/ping', timeout=4)"
# Only the web server can reach this port, so its X-Forwarded-For is trusted. Without it all visitors share one rate limit.
CMD ["sh", "-c", "exec uvicorn ivvsp.main:app --host 0.0.0.0 --port 8080 --workers ${IVVSP_WORKERS:-2} --proxy-headers --forwarded-allow-ips '*'"]
