# ENA4 koffiebar | versie: automatisch-v4.4-public.1
FROM python:3.13-slim-bookworm
LABEL org.opencontainers.image.version="automatisch-v4.4-public.1"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    XDG_DATA_HOME=/data \
    ENA4_DATA_DIR=/data \
    ENA4_HOST=0.0.0.0 \
    ENA4_CLI=/usr/local/bin/jura-connect \
    ENA4_REQUIRE_AUTH=1 \
    ENA4_PASSWORD_FILE=/data/web-password

WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --require-hashes -r requirements.txt \
    && groupadd --gid 1000 ena4 \
    && useradd --uid 1000 --gid 1000 --create-home --no-log-init ena4 \
    && mkdir -p /data \
    && chown ena4:ena4 /data

COPY --chown=ena4:ena4 server.py index.html app.js LICENSE THIRD_PARTY_NOTICES.md ./
RUN python -c "import server; from pathlib import Path; assert server.APP_VERSION == 'automatisch-v4.4-public.1', 'server.py is verouderd'; assert all('versie: automatisch-v4.4-public.1' in Path(name).read_text().splitlines()[1] for name in ['server.py', 'index.html', 'app.js']), 'versieheaders komen niet overeen'; assert callable(getattr(server.Controller, 'snapshot', None)), 'gezamenlijke uitlezing ontbreekt'; assert callable(getattr(server.JuraSession, 'counters', None)), 'tellerfunctie ontbreekt'; assert '__ENA4_VERSION__' in Path('index.html').read_text(), 'index.html is verouderd'; assert \"UI_VERSION = 'automatisch-v4.4-public.1'\" in Path('app.js').read_text(), 'app.js is verouderd'; assert \"api('snapshot')\" in Path('app.js').read_text(), 'gezamenlijke uitlezing ontbreekt in app.js'"
USER 1000:1000
EXPOSE 8765
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=3).close()"
CMD ["python", "server.py"]
