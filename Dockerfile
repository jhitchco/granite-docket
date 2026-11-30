# Railway service for Granite Docket (GD-28 phase 2): Caddy serves the site from the /data volume and
# supercronic runs the weekly and daily crawls in the same container, because a volume mounts on one service only.
FROM caddy:2 AS caddy

FROM python:3.12-slim
ARG SUPERCRONIC_VERSION=v0.2.51
ARG SUPERCRONIC_SHA1=1692066e350a88ff4d7d6474fe3c7a6c41ec5e89
ARG GH_VERSION=2.106.0

RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr sqlite3 git ca-certificates curl tini \
 && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL -o /usr/local/bin/supercronic \
      "https://github.com/aptible/supercronic/releases/download/${SUPERCRONIC_VERSION}/supercronic-linux-amd64" \
 && echo "${SUPERCRONIC_SHA1}  /usr/local/bin/supercronic" | sha1sum -c - \
 && chmod +x /usr/local/bin/supercronic
RUN curl -fsSL "https://github.com/cli/cli/releases/download/v${GH_VERSION}/gh_${GH_VERSION}_linux_amd64.tar.gz" \
      | tar -xz -C /tmp \
 && mv /tmp/gh_${GH_VERSION}_linux_amd64/bin/gh /usr/local/bin/gh && rm -rf /tmp/gh_*
COPY --from=caddy /usr/bin/caddy /usr/local/bin/caddy
RUN pip install --no-cache-dir requests beautifulsoup4 lxml pymupdf openpyxl psutil anthropic

WORKDIR /app
# The jobs run from a clone of main on the volume (/data/repo); the image carries only the runtime scripts and a
# copy of docs/ to serve until the volume has a built site.
COPY Caddyfile /app/Caddyfile
COPY railway /app/railway
COPY docs /app/docs
RUN chmod +x /app/railway/*.sh
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["/app/railway/start.sh"]
