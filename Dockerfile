# ats-parser API image: Ubuntu 24.04 (Python 3.12) + LibreOffice headless for PDF export.
ARG BASE_IMAGE=ubuntu:24.04
FROM ${BASE_IMAGE}

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_NATIVE_TLS=1 \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    PIP_CERT=/etc/ssl/certs/ca-certificates.crt

# Optional: behind a TLS-intercepting proxy, pass its CA as a build secret:
#   docker build --secret id=ca,src=/path/ca.crt --build-arg https_proxy=... .
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then \
      sed -i 's#http://#https://#g' /etc/apt/sources.list.d/ubuntu.sources \
      && mkdir -p /usr/local/share/ca-certificates /etc/ssl/certs \
      && cp /run/secrets/ca /usr/local/share/ca-certificates/build-ca.crt \
      && cat /run/secrets/ca >> /etc/ssl/certs/ca-certificates.crt; \
    fi \
 && apt-get update \
 && apt-get install -y \
      --no-install-recommends ca-certificates python3 python3-venv \
      libreoffice-writer-nogui fonts-liberation fonts-crosextra-carlito fonts-dejavu-core \
 && update-ca-certificates \
 && rm -rf /var/lib/apt/lists/*

RUN python3 -m venv /opt/uv && /opt/uv/bin/pip install --no-cache-dir "uv>=0.11,<0.12" \
 && ln -s /opt/uv/bin/uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project --python /usr/bin/python3
COPY ats_parser ./ats_parser
COPY data/headings.yaml ./data/headings.yaml
COPY data/profiles ./data/profiles
RUN uv sync --frozen --no-dev --python /usr/bin/python3

RUN useradd --create-home --home-dir /home/app app \
 && mkdir -p /var/lib/ats && chown app /var/lib/ats
USER app
ENV HOME=/home/app \
    PATH="/app/.venv/bin:$PATH" \
    ATS_DATABASE_URL=sqlite:////var/lib/ats/ats_parser.db
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["uvicorn", "ats_parser.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
