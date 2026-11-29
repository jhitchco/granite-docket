# Railway web service, GD-28 phase 1: serve the committed static site (docs/) with Caddy.
# Phase 2 replaces this with a Python image that also runs the crawls.
FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY docs /srv
