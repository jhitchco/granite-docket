# Granite Docket

Collects public meeting records (agendas, minutes, packets, warrants, notices) from all 234 New Hampshire municipalities, scans them for topics (data centers, nuclear, housing, plus alert-only energy topics) and publishes a static site: https://granitedocket.starcube.tech/ (also served at https://granite-docket.up.railway.app/)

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
| Static site | `site.py` (calls `housing_site.py`, `maps.py`, `energy.py`, `willing.py`) | `docs/` |
| Hand-added documents | `import_inbox.py --publish` | files from `inbox/<Town>/` |
| Original files to the PC archive | `pull_raw.py` (Windows scheduled task, Mondays) | `raw/` on the PC |

Topics live in `keywords.json`, each with a `group` (energy, data_center; housing is alert-only in `alerts_keywords.json`). Energy subtopics: solar, battery storage, wind, transmission, community power, natural gas, hydropower, nuclear, EV charging, efficiency. `report.py` scores every topic into the `hits` table (topics with a `prefilter` FTS query skip documents that can't match), but `hits.csv` and `report.html` carry only nuclear and data centers. Text is normalized before matching (`report.normalize`: whitespace collapsed, hyphenated line breaks rejoined), because PDF text splits phrases across lines. The site, Energy page and alerts show a hit when `report.shown` says so: score 8 or more with land-use words nearby, or any nuclear hit naming a small reactor outright (micro-nuclear, mini-nuclear, SMR, modular or advanced reactor, small-scale or pocket nuclear), whatever its score (GD-41). Nuclear excludes drop emergency-plan and reference boilerplate (improvised nuclear device, NRC acronym tables, nuclear density test methods, nuclear households, supranuclear, nuclear winter). The Energy page (`energy.py`, `energy.js`) shades towns by record count; nuclear and data centers keep their own stance pages, and Nuclear has its own nav item ahead of Energy. The per-town stance reads on the Nuclear and Data centers pages come from `mapdata/insights_<topic>.json`, written by hand (Claude reading the records) and dated by its `reviewed` field; re-read the towns whose records changed after any matcher or coverage change, because a town marked not relevant stays in the quiet list whatever new records it gets. A new energy subtopic needs a hand read of about 20 matching records before it ships.

`housing.py dra` reads the NH DRA spreadsheets in `dra/`, which are downloaded by hand (revenue.nh.gov blocks scripts). Map inputs live in `mapdata/` (`insights_<topic>.json`, `big_builds.json`, `nh_towns.json`).

## Data

- `nh_meetings.db` (SQLite, about 2.3 GB) is not in git. It lives as `nh_meetings.db.gz` on the repo's `data` release and every crawl run replaces it. Download it with `gh release download data -p nh_meetings.db.gz`. Never upload over it from a session.
- Hand imports (towns that block crawlers, GD-29): put files in `inbox/<Town>/` locally, copy them to Railway with `tar -cf - --exclude=_done -C inbox . | ssh <railway ssh> 'mkdir -p /data/repo/inbox && tar -xf - -C /data/repo/inbox'`, run `cd /data/repo && flock -n /data/job.lock python import_inbox.py` there, then `TOWNS="<a blocked town>" /app/railway/run_job.sh daily 30` to OCR, rescan, rebuild and publish (the crawl step skips the blocked town). `--publish` is retired. On 2026-11-30, 285 records from nine towns (last 180 days of planning, ZBA, select board, council, conservation and energy minutes) came in this way, collected in Jeremy's Chrome; Jeremy clears any human check, never Claude. On 2026-12-21 Weare (Cloudflare-blocked) added 88 more the same way (GD-41). Hand-imported records are stored as `inbox://<Town>/<file>`; `links.public` turns those into the town's records page (`PAGES` in `links.py`) or home page wherever the site, alerts, digest, Slack and calendars show a link, while `hits.csv` keeps the stored address (GD-42).
- `housing.db` (a few MB) is committed; the weekly job and `import_inbox.py --publish` commit it with `docs/` and `hits.csv`.
- `docs/` is the published site. Railway (project `granite-docket`, service `web`) rebuilds the Caddy image in the `Dockerfile` and serves it on every push to `main`. The old GitHub Pages address now redirects there: `pages_redirect.py` turns each HTML page into a redirect and copies feeds and calendars unchanged (`.github/workflows/deploy.yml`, plus the last step of the weekly and daily jobs).
- The crawls run on Railway (see Railway below): every town Mondays 07:00 UTC (120-day look-back, 330 minutes, 24 workers), and a daily crawl at 10:30 UTC every day but Monday (30-day look-back, 90 minutes, 24 workers) whose town list comes from `crawl_plan.py`: the pilot towns in `civic.json`, then up to 30 watch-list towns (most nuclear, energy or data center records in the last 120 days), then the longest-unvisited towns, crawled in that order (`nhmeet.py --keep-order`). Don't run imports or rebuilds while a crawl runs.
- The Monday crawl takes the towns least recently crawled first. A town takes about 43 crawler-minutes, so Monday covers about 180 towns and the six daily runs about 50 each; together every crawlable town is visited about once a week. Each Slack crawl notice reports how many crawlable towns haven't been visited in 7 days; it should stay at zero.
- CivicPlus towns also get their Archive Center read (`civicplus_archive` in `nhmeet.py`): its boards' recent minutes sit in drop-downs on `/Archive.aspx`, which the general walk can't follow (Concord's planning board minutes were missing until GD-41).
- `seeds.json` lists agenda pages a town's crawl visits first, for towns whose planning board or ZBA the general walk misses (Plymouth, Raymond's eCode360 library). A seed on another host opens only its first path folder there. To find gaps: crawlable towns with no planning or zoning records for meetings in the last 12 months (68 on 2026-11-30, many of them small towns without a ZBA); several load their agenda lists by script (Milford, Epsom) and need a platform-specific crawler.
- `meeting_date` is the meeting a record is for, not when the town posted it (notices come before the meeting, minutes after). `fetched_at` is when the crawler first stored it, which means "newly posted" only after that town's first crawl. `dates.py` holds the rules the site, maps, calendars and alerts share: no meeting dates over 120 days out, no minutes dated ahead (both are misread file names), upcoming meetings listed apart from held ones.
- Railway's database on the volume is the live copy; the `data` release is its Monday backup. `.github/workflows/weekly.yml` and `daily.yml` no longer run on a schedule and are a by-hand fallback only: set `CRON_ENABLED=0` on Railway before running one, because they start from the release and would push a site missing the week's Railway crawls.

## Commands

- `pip install requests beautifulsoup4 lxml pymupdf openpyxl psutil anthropic` (plus `tesseract-ocr` for OCR).
- `python nhmeet.py crawl` (incremental), `python ocr.py`, `python report.py`, `python housing.py projects`, `python site.py`. The weekly job runs this sequence plus `housing.py fetch` and `housing.py dra`.

## Tests

- There is no test suite, linter or CI check. Verify a change by running the affected steps against a downloaded copy of the database and looking at the regenerated pages in `docs/`. Say in every PR what was not tested.

## Rules

- Polite crawling: obey robots.txt, about 4 requests per second per town, never bypass bot challenges. The crawler identifies itself as `GraniteDocketBot/1.0 (+https://granitedocket.starcube.tech/coverage/)` (`UA` in `nhmeet.py`); the old browser-style name was blocked by several town hosts. Manchester's robots.txt disallows `/Portals/`, where its planning board and ZBA files live, so those stay missing unless the city allows us.
- Mettison reads `hits.csv` (nuclear rows only) and `mapdata/insights_nuclear.json` every 6 hours; don't rename or reshape them without updating Mettison.
- "What they seem to be thinking" text is an AI read of records, not the town's words; keep it labeled that way.
- Quotes on town-records pages link to their source. No generated answers presented as fact.
- StarCube outreach material built on this data stays out of the public site and this repo. Ask Jeremy before referencing it.
- Public repo: no secrets, no private notes, no customer or outreach lists.

## Railway

- One service, `web`, in Railway project `granite-docket`, with a volume at `/data`. Custom domain `granitedocket.starcube.tech` (CNAME and `_railway-verify` TXT in the `starcube.tech` zone, Google nameservers); `alerts.py`, `cal.py`, `alerts.js`, `pages_redirect.py` and `railway/send_digest.py` use it as the site address. It builds the root `Dockerfile` on every push to `main`. A volume mounts on one service only, so Caddy and the crawls share the container.
- `railway/start.sh` starts the sign-up service (`railway/subscribe.py`, which Caddy reaches at `/api/*`) and Caddy, which serves `/data/site/current`, and runs `railway/crontab` with supercronic only when `CRON_ENABLED=1`.
- `railway/run_job.sh weekly|daily [since_days]` runs the steps of `weekly.yml` / `daily.yml` against a clone of `main` at `/data/repo`. Each run builds the site, swaps it in, checkpoints the database and backs it up weekly to the `data` release, bundles `raw/` to `raw-archive` and then deletes it, emails the digest (`railway/send_digest.py`), posts to Slack (`railway/notify.py`) and pushes `docs/`, `hits.csv`, `housing.db` and `digests/` to `main` last. A lock file keeps runs from overlapping. Logs are in `/data/logs`.
- Variables: `GITHUB_TOKEN` (fine-grained, contents read/write on this repo), `CRON_ENABLED=1`, `SENDGRID_STARCUBE_API_KEY` (StarCube's SendGrid key; all mail goes from `MAIL_FROM`, default jeremy@starcube.tech), `DIGEST_TO`, `ANTHROPIC_API_KEY` (digest summaries), `SLACK_WEBHOOK_URL` (#granitedocket incoming webhook), and optionally `DIGEST_PERIODS=weekly,daily`, `SLACK_DAILY_MAX` (default 3). `SENDGRID_API_KEY` with `DIGEST_FROM` is the older owner-only fallback.
- Railway's network reaches about 40 town sites that refused connections from GitHub Actions. Sites behind a Cloudflare challenge (`blocked_bot_challenge`) stay skipped.
- The job's push redeploys the service. A deploy while a job runs kills that job, so don't merge to `main` during the Monday crawl (07:00 to about 14:00 UTC) or the daily one (10:30 to about 12:30 UTC).
- Manual run: `railway ssh --service web`, then `nohup /app/railway/run_job.sh daily >/dev/null 2>&1 &` and watch `/data/logs`. For other towns or a longer look-back: `TOWNS="A,B,C" /app/railway/run_job.sh daily 120`. The container has no `ps`/`pgrep`; `flock -n /data/job.lock true` succeeds only when no job is running.

## Mail

- The Railway weekly job emails the digest (`digest.py`, text plus HTML) to `DIGEST_TO` through the SendGrid HTTPS API (Railway Hobby blocks SMTP). Without the SendGrid variables it prints the digest instead.
- The digest groups records in Jeremy's order: Nuclear, Energy, Data centers, Housing (`GROUPS` and `SECTIONS` in `digest.py`; the same order on the sign-up form, the nav and Slack). Energy includes nuclear for subscriptions, but the email shows Nuclear as its own first section (saying so when there is nothing new) and Energy without it. Each item gets a one-line summary and a for / neutral / against signal from Claude Opus 5.5 (`summarize.py`, needs `ANTHROPIC_API_KEY`), cached per document and topic in the `summaries` table of `nh_meetings.db`, so each record is summarized once. Without the key or when a call fails, the item keeps its excerpt. The email labels summaries and signals as an AI read of the record; keep that label.
- Subscribers (GD-22): the form on the alerts page posts to `railway/subscribe.py`, which emails a confirmation link (double opt-in) and posts each confirmed sign-up, address included, to #granitedocket (private to StarCube people under NDA, as the privacy page says); only confirmed addresses get the weekly digest for their groups and town, one message each, with an unsubscribe link and List-Unsubscribe headers. Unsubscribing keeps only the address and date. The postal address in the footer is StarCube's (`railway/mail.py`).
- Subscriber addresses live in `/data/subscribers.db` on the Railway volume. They may appear in #granitedocket (Jeremy's decision, 2026-11-30; keep the channel private to NDA'd StarCube people and keep the privacy page saying so), but never in git, `nh_meetings.db` (its backup is public), logs, tickets or anything public. The service logs a short hash, never the address.
- There are no RSS/Atom feeds (removed 2026-11-30, Jeremy: the weekly email and Slack cover alerts). The `.ics` meeting calendars stay.
- Each weekly digest (full version) is saved to `digests/<date>.json` and shown at `/digest/` (`digest.archive`, `digest.pages`).

## Slack

- `railway/notify.py` posts to #granitedocket in the StarCube workspace: one notice per job (done or failed, with counts, new matches by group, subscriber counts, and the weekly digest link), at most `SLACK_DAILY_MAX` system notices a day, plus every new nuclear record (one message per run, with its summary and signal). State is in `/data/slack_state.json`. A Slack failure never fails a crawl.

## Workflow

- One branch per ticket (`gd-<n>-<slug>`), commits start `GD-<n>:`, PR into `main` with the Notion ticket link, ticket gets the PR URL. Claude merges its own PRs (Jeremy, 2026-11-30), outside the crawl windows below.
- The repo does not auto-delete merged branches: merge stacked PRs with a merge commit and delete each branch after merging, or retarget the next PR to `main`.
- Commits are authored as Jeremy Hitchcock <github@sleepzero.com>.
