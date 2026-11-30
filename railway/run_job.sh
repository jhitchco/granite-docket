#!/bin/bash
# One crawl run on Railway: the steps of the old weekly.yml / daily.yml, on the /data volume.
#
#   /app/railway/run_job.sh weekly [since_days]     every town (default 120 days back)
#   /app/railway/run_job.sh daily  [since_days]     pilot towns, the watch list, then the longest-unvisited towns
#                                                   (crawl_plan.py; default 30 days back). TOWNS="A,B" overrides.
#
# Order matters: the git push comes last because it makes Railway redeploy (and restart) this service.
# Needs GITHUB_TOKEN (fine-grained, contents read/write on jhitchco/granite-docket).
set -uo pipefail

KIND="${1:?usage: run_job.sh weekly|daily [since_days]}"
case "$KIND" in weekly) SINCE="${2:-120}";; daily) SINCE="${2:-30}";; *) echo "unknown job: $KIND"; exit 2;; esac
DATA="${DATA_DIR:-/data}"
REPO="$DATA/repo"
SLUG="jhitchco/granite-docket"
STAMP="$(date -u +%Y%m%dT%H%MZ)"
mkdir -p "$DATA/logs" "$DATA/tmp" "$DATA/site"
LOG="$DATA/logs/$KIND-$STAMP.log"
exec > >(tee -a "$LOG") 2>&1
ls -1t "$DATA"/logs/*.log 2>/dev/null | tail -n +61 | xargs -r rm -f   # keep the last 60 logs

# one job at a time (replaces the Actions concurrency group); a second job waits up to 6 hours
exec 9>"$DATA/job.lock"
flock -w 21600 9 || { echo "$KIND: another job held the lock for 6 hours; giving up"; exit 1; }

step() { echo "== $(date -u +%H:%M:%S) $*"; }
: "${GITHUB_TOKEN:?GITHUB_TOKEN is not set}"
export GH_TOKEN="$GITHUB_TOKEN" PYTHONIOENCODING=utf8
# git reads the token from the environment at run time; it is never written to .git/config
GIT_AUTH=(-c "credential.helper=" -c 'credential.helper=!f() { echo username=x-access-token; echo "password=$GITHUB_TOKEN"; }; f')

step "$KIND job starts, $SINCE days back"
if [ ! -d "$REPO/.git" ]; then
  step "clone $SLUG"
  git "${GIT_AUTH[@]}" clone -q "https://github.com/$SLUG.git" "$REPO" || exit 1
fi
cd "$REPO"
git "${GIT_AUTH[@]}" fetch -q origin main && git reset -q --hard origin/main || { echo "could not update the clone"; exit 1; }
git config user.name "granite-docket-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
echo "code at $(git log --oneline -1)"

if [ ! -f nh_meetings.db ]; then
  step "seed the database from the data release"
  gh release download data -R "$SLUG" -p nh_meetings.db.gz -D "$DATA/tmp" --clobber && gunzip -c "$DATA/tmp/nh_meetings.db.gz" > nh_meetings.db \
    && rm -f "$DATA/tmp/nh_meetings.db.gz" || { echo "seeding failed"; rm -f nh_meetings.db; exit 1; }
fi

build() {
  set -e
  if [ "$KIND" = weekly ]; then
    step crawl; python nhmeet.py crawl --since-days "$SINCE" --workers 24 --max-minutes 330
    step ocr; timeout 40m python ocr.py --workers 4 || echo "OCR stopped at the time limit; the rest carries to next week"
    step report; python report.py
    step housing; python housing.py fetch; python housing.py projects; python housing.py dra
  else
    # with the Monday crawl this visits every crawlable town about once a week (GD-37)
    TOWNS="${TOWNS:-$(python crawl_plan.py)}"
    python crawl_plan.py --explain || true
    step "crawl (pilot, watch list, longest-unvisited)"; python nhmeet.py crawl --towns "$TOWNS" --keep-order --since-days "$SINCE" --workers 24 --max-minutes 90
    step ocr; timeout 15m python ocr.py --workers 4 || echo "OCR stopped at the time limit; the rest carries to the next run"
    step report; python report.py
  fi
  step site; python site.py
}
( build ); BUILD_OK=$?

if [ $BUILD_OK -eq 0 ]; then
  step "swap in the new site"
  NEW="$DATA/site/build-$STAMP"
  rm -rf "$NEW" && cp -r docs "$NEW" && ln -sfn "$NEW" "$DATA/site/current.tmp" && mv -T "$DATA/site/current.tmp" "$DATA/site/current"
  CUR="$(readlink "$DATA/site/current")"
  for d in "$DATA"/site/build-* "$DATA"/site/initial; do [ -e "$d" ] && [ "$d" != "$CUR" ] && rm -rf "$d"; done
else
  echo "build failed (exit $BUILD_OK); the live site is unchanged"
fi

# always: keep the database consistent, back it up weekly, and hand new originals to the PC archive
[ -f nh_meetings.db ] && sqlite3 nh_meetings.db "PRAGMA wal_checkpoint(TRUNCATE);" >/dev/null || true
if [ "$KIND" = weekly ] && [ -f nh_meetings.db ]; then
  step "back up the database to the data release"
  gzip -c nh_meetings.db > "$DATA/tmp/nh_meetings.db.gz" && gh release upload data -R "$SLUG" "$DATA/tmp/nh_meetings.db.gz" --clobber \
    || echo "database backup failed"
  rm -f "$DATA/tmp/nh_meetings.db.gz"
fi
if [ -d raw ] && [ -n "$(ls -A raw)" ]; then
  step "bundle new original files for the PC archive"
  tag="raw-$(date -u +%Y%m%d)$([ "$KIND" = daily ] && echo -daily)"
  rm -f "$DATA"/tmp/raw-*.tar.part*
  if tar -cf - raw | split -b 1900m -d - "$DATA/tmp/$tag.tar.part" && gh release upload raw-archive -R "$SLUG" "$DATA"/tmp/$tag.tar.part* --clobber; then
    rm -rf raw   # pull_raw.py on the PC fetches the bundle; the volume keeps only the database
  else
    echo "raw bundle upload failed; raw/ stays for the next run"
  fi
  rm -f "$DATA"/tmp/raw-*.tar.part*
fi

[ $BUILD_OK -eq 0 ] || { python /app/railway/notify.py job "$KIND" failed "$LOG"; exit $BUILD_OK; }

if [ "$KIND" = weekly ] || [[ ",${DIGEST_PERIODS:-weekly}," == *",$KIND,"* ]]; then
  step "email the $KIND digest"
  python /app/railway/send_digest.py "$KIND" || echo "digest failed"
fi

# Slack (#granitedocket): new nuclear records always; one job notice, capped at SLACK_DAILY_MAX a day. Posted before
# the push, because the push redeploys and restarts this container.
step "slack notices"
python /app/railway/notify.py nuclear
python /app/railway/notify.py job "$KIND" done "$LOG"

step "publish to main"
if [ "$KIND" = weekly ]; then git add docs hits.csv housing.db $([ -d digests ] && echo digests); else git add docs hits.csv; fi
if git diff --cached --quiet; then
  echo "no changes"
else
  git commit -q -m "$([ "$KIND" = weekly ] && echo Weekly || echo Daily) update $(date -u +%F)"
  git "${GIT_AUTH[@]}" pull -q --rebase origin main && git "${GIT_AUTH[@]}" push -q origin HEAD:main || { echo "push failed"; python /app/railway/notify.py job "$KIND" failed "$LOG"; exit 1; }
fi
step "$KIND job done"
