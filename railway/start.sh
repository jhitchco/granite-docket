#!/bin/sh
# Container entrypoint: serve the site with Caddy; run the crawl schedule when CRON_ENABLED=1.
set -eu
DATA="${DATA_DIR:-/data}"
mkdir -p "$DATA/site" "$DATA/logs"
if [ ! -e "$DATA/site/current" ]; then
  # first boot on an empty volume: serve the copy of docs/ baked into the image until a job builds one
  rm -rf "$DATA/site/initial"
  cp -r /app/docs "$DATA/site/initial"
  ln -sfn "$DATA/site/initial" "$DATA/site/current"
fi

if [ "${CRON_ENABLED:-0}" = "1" ]; then
  echo "start: crawl schedule on (railway/crontab)"
  supercronic -passthrough-logs /app/railway/crontab &
else
  echo "start: crawl schedule off (set CRON_ENABLED=1 to turn it on)"
fi

# the sign-up service behind /api/* (railway/subscribe.py); restarted if it ever stops
( while true; do python /app/railway/subscribe.py; echo "subscribe: stopped; restarting in 5 s"; sleep 5; done ) &

# Caddy in the foreground: if it stops, the container exits and Railway restarts it
exec caddy run --config /app/Caddyfile --adapter caddyfile
