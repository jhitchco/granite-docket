# Granite Docket

Collects public meeting records (agendas, minutes, packets, warrants, notices) from all 234 New Hampshire municipalities, scans them for topics (data centers, nuclear, housing, plus alert-only energy topics) and publishes a static site: https://granite-docket.up.railway.app/

## Read first

- `README.md`: the pipeline, the database schema and how the crawler works.
- Notion: Granite Docket Context & Reference Docs (under the StarCube domain) and the Granite Docket Queue (tickets GD-n): https://app.notion.com/p/424f42547ff2814abad3eba1bf198dea

## Pipeline

| Step | Script | Output |
|---|---|---|
| Town list and websites | `towns.py` | `towns_raw.json` |
| Platform fingerprint, URL repair | `fingerprint.py`, `resolve_sites.py` | `towns.json` |
| Crawl, download, text extraction (OCR for scans) | `nhmeet.py crawl`, `ocr.py` | `nh_meetings.db`, `raw/<Town>/` |
| Keyword scan and report | `report.py` (`keywords.json`) | `hits` table, `hits.csv`, `report.html` |
| Housing data | `housing.py fetch`, `housing.py projects`, `housing.py dra` | `housing.db` (committed) |
| Static site | `site.py` (calls `housing_site.py`, `maps.py`, `willing.py`) | `docs/` |
| Hand-added documents | `import_inbox.py --publish` | files from `inbox/<Town>/` |
| Original files to the PC archive | `pull_raw.py` (Windows scheduled task, Mondays) | `raw/` on the PC |

`housing.py dra` reads the NH DRA spreadsheets in `dra/`, which are downloaded by hand (revenue.nh.gov blocks scripts). Map inputs live in `mapdata/` (`insights_<topic>.json`, `big_builds.json`, `nh_towns.json`).

## Data

- `nh_meetings.db` (SQLite, about 2.3 GB) is not in git. It lives as `nh_meetings.db.gz` on the repo's `data` release and every crawl run replaces it. Download it with `gh release download data -p nh_meetings.db.gz`. Never upload over it from a session.
- `housing.db` (a few MB) is committed; the weekly job and `import_inbox.py --publish` commit it with `docs/` and `hits.csv`.
- `docs/` is the published site. Railway (project `granite-docket`, service `web`) rebuilds the Caddy image in the `Dockerfile` and serves it on every push to `main`. The old GitHub Pages address now redirects there: `pages_redirect.py` turns each HTML page into a redirect and copies feeds and calendars unchanged (`.github/workflows/deploy.yml`, plus the last step of the weekly and daily jobs).
- Weekly recrawl of every town Mondays 07:00 UTC (`.github/workflows/weekly.yml`, 120-day look-back). Don't run imports or rebuilds while it runs.
- Daily recrawl of the pilot towns in `civic.json`, 10:30 UTC every day but Monday (`.github/workflows/daily.yml`). It shares the `weekly-recrawl` concurrency group, so the two never overlap.
- Both jobs are ported to Railway (`railway/run_job.sh`, see Railway below). They move there at cutover; until then the Actions schedules run and Railway keeps `CRON_ENABLED` off.

## Commands

- `pip install requests beautifulsoup4 lxml pymupdf openpyxl psutil` (plus `tesseract-ocr` for OCR).
- `python nhmeet.py crawl` (incremental), `python ocr.py`, `python report.py`, `python housing.py projects`, `python site.py`. The weekly job runs this sequence plus `housing.py fetch` and `housing.py dra`.

## Tests

- There is no test suite, linter or CI check. Verify a change by running the affected steps against a downloaded copy of the database and looking at the regenerated pages in `docs/`. Say in every PR what was not tested.

## Rules

- Polite crawling: obey robots.txt, about 4 requests per second per town, never bypass bot challenges.
- Mettison reads `hits.csv` and `mapdata/insights_nuclear.json` every 6 hours; don't rename or reshape them without updating Mettison.
- "What they seem to be thinking" text is an AI read of records, not the town's words; keep it labeled that way.
- Quotes on town-records pages link to their source. No generated answers presented as fact.
- StarCube outreach material built on this data stays out of the public site and this repo. Ask Jeremy before referencing it.
- Public repo: no secrets, no private notes, no customer or outreach lists.

## Railway

- One service, `web`, in Railway project `granite-docket`, with a volume at `/data`. It builds the root `Dockerfile` on every push to `main`. A volume mounts on one service only, so Caddy and the crawls share the container.
- `railway/start.sh` starts Caddy, which serves `/data/site/current`, and runs `railway/crontab` with supercronic only when `CRON_ENABLED=1`.
- `railway/run_job.sh weekly|daily [since_days]` runs the steps of `weekly.yml` / `daily.yml` against a clone of `main` at `/data/repo`. Each run builds the site, swaps it in, checkpoints the database and backs it up weekly to the `data` release, bundles `raw/` to `raw-archive` and then deletes it, emails the digest (`railway/send_digest.py`, SendGrid HTTPS API) and pushes `docs/`, `hits.csv` and `housing.db` to `main` last. A lock file keeps runs from overlapping. Logs are in `/data/logs`.
- Variables: `GITHUB_TOKEN` (fine-grained, contents read/write on this repo), `CRON_ENABLED`, `SENDGRID_API_KEY`, `DIGEST_FROM`, `DIGEST_TO`, and optionally `DIGEST_PERIODS=weekly,daily`.
- The job's push redeploys the service. A deploy while a job runs kills that job, so don't merge to `main` during the Monday crawl (07:00 to about 12:00 UTC).
- Manual run: `railway ssh --service web`, then `nohup /app/railway/run_job.sh daily >/dev/null 2>&1 &` and watch `/data/logs`.

## Mail

- The Railway weekly job emails `alerts.py digest` to `DIGEST_TO` through the SendGrid HTTPS API (Railway Hobby blocks SMTP). Without the SendGrid variables it prints the digest instead. Email to subscribers stays with GD-22.

## Workflow

- One branch per ticket (`gd-<n>-<slug>`), commits start `GD-<n>:`, PR into `main` with the Notion ticket link, ticket gets the PR URL. Jeremy merges.
- The repo does not auto-delete merged branches: merge stacked PRs with a merge commit and delete each branch after merging, or retarget the next PR to `main`.
- Commits are authored as Jeremy Hitchcock <github@sleepzero.com>.
