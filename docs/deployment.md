# Production deployment

unbubble runs on one Infomaniak VPS at `/opt/unbubble` using Docker Compose.
Caddy is the only public ingress and terminates HTTPS for `unbubble.ch`,
`ops.unbubble.ch`, and `analytics.unbubble.ch`.

## Runtime layout

| Service | Purpose |
| --- | --- |
| `web` | Nuxt frontend |
| `api` | FastAPI read API |
| `dagster-code`, `dagster-daemon`, `dagster-webserver` | Scheduled pipeline and operations UI |
| `postgres` | Application, Dagster, and Umami databases |
| `qdrant` | Vector search |
| `umami` | Self-hosted, privacy-friendly analytics |
| `ops-monitor` | Health checks and Telegram alerts |
| `caddy` | TLS, routing, and authentication |

Inference is intentionally split across providers:

- Mistral AI (EU) supplies DeepSeek V4.1 Flash (`deepseek-v4-1-flash-1017`) with automatic prompt caching.
- OVHcloud (EU) supplies BGE-M3 through its `/api/text2vec` endpoint.
- Black Forest Labs (EU, `api.eu.bfl.ai`) generates editorial illustrations (`flux-3.1-image`, `mode="fast"`), screened to transparent WebP and stored in a dedicated public-read Infomaniak S3 container proxied same-origin at `/illustrations/*`.
- Infomaniak (CH) supplies the Cohere-compatible reranker and S3 object storage.
- OVHcloud AI Endpoints (EU) supplies the `clef-flash` System One decision
  model (`https://oai.endpoints.kepler.ai.cloud.ovh.net/api/v1/systemone`) when
  `UNBUBBLE_RERANKER_API_FORMAT=jev` (and optionally
  `UNBUBBLE_DECISIONS_BACKEND=jev`; `UNBUBBLE_JEV_API_KEY`;
  [decision 0035](decisions/0035-decision-model-for-placement.md)). With
  `UNBUBBLE_DECISIONS_BACKEND=llm`, closed checks stay on Mistral EU while
  OVHcloud scores candidate pairs. OpenRouter's TypeSafe Jev remains supported
  via `UNBUBBLE_JEV_API_BASE`.

Provider credentials are runtime secrets and are never stored in GitHub or in
the repository. The VPS reads them from `/opt/unbubble/.env` (mode `600`).

## Normal release path

Pushing to `main` starts `.github/workflows/release.yml`:

1. OpenAPI, Python, frontend, migration, and test checks run.
2. API, pipeline, and web images are built with SBOM/provenance and pushed to
   GHCR, tagged with the exact commit SHA.
3. The workflow transfers a source bundle to the VPS over the deployment SSH
   key. The VPS has no GitHub clone credential.
4. The release script resets any interrupted tracked changes, checks out the
   immutable SHA, pulls the candidate images, and contract-tests all three
   providers while the current stack is still serving traffic.
5. It then cancels writers, creates a verified pre-migration backup, migrates,
   seeds, starts the stack, waits for API/Dagster readiness, renders the three
   front pages and the ten newest stories in each language into the web
   container's page cache (`deploy/scripts/warm-web-cache.mjs`), and installs
   the backup cron. A page that fails to warm is a `::warning::` on the
   workflow run, not a failed release. The only planned interruption is the
   short database quiesce/migration/restart window; slow provider checks no
   longer take the site offline.
6. Last, it checks that Dagster still launches runs. Healthy containers do not
   prove that: on 2026-10-03 the daemon launched nothing for four hours after
   a release that passed every readiness check. The script submits one
   `observe_prompts` run (two prompt files read, no model call) through the
   run queue and waits, polling every 30 s for up to 10 minutes, until a run
   created since activation has started (`ops await-launch`, rule in
   `unbubble_pipeline/launch_check.py`). Waiting for the schedule instead would
   take up to 30 minutes, since ingestion ticks only at :07 and :37. Runs the
   release cancelled count for nothing. A schedule tick that failed since
   activation, or a run that failed before it started, fails the check at
   once. On failure the log shows the recent runs, each daemon's heartbeat and
   errors, and the daemon log lines since activation that report a problem;
   the workflow fails with a `::error::`. The stack stays up as it is, since
   restarting it would not make the daemon launch.

The deployment is fail-safe before migration: if backup, image pull, or the
provider contract check fails, the previous image tag is restored. A successful
release prints the running SHA in the workflow and in the container metadata.

## Commands

The repository Makefile is the operator interface. Run `make help` for the
complete list. The production helpers require `ssh`, `scp`, and (for a manual
workflow dispatch) the authenticated `gh` CLI.

```sh
make prod-status                         # service state and image tag
make prod-logs SERVICE=api               # follow one service's logs
make prod-backup                         # run and verify an immediate backup
make prod-sync-env                       # upload local .env.production safely
make prod-deploy                         # manually dispatch the GitHub release
```

Code should not be copied to the VPS by hand. Commit and push to `main`; CI is
the only supported code deployment path. `make prod-sync-env` exists for key
rotation and other runtime-only changes. It uploads the mode-600 file to a
temporary path, atomically replaces `/opt/unbubble/.env`, and does not restart
containers; run `make prod-deploy` afterwards when a restart is required.

The host, user, SSH key, and remote directory are not in the Makefile, because
one deployment's server address is not a useful default for anybody else's.
Every target that opens an SSH connection refuses to run until `PROD_HOST` is
set, and says so. Set it per call:

```sh
make prod-status PROD_HOST=vps.example.net PROD_USER=ubuntu
```

or once per machine, in an untracked `.make.local` beside the Makefile:

```make
PROD_HOST = vps.example.net
PROD_USER = ubuntu
PROD_DIR  = /opt/unbubble
PROD_SSH_KEY = $(HOME)/.ssh/unbubble-prod
```

## The public origin

Every absolute URL the site emits -- canonical and hreflang links, `og:url`,
`og:image`, the story JSON-LD, the share link, `robots.txt`, the sitemap and
`llms.txt` -- is built from `NUXT_PUBLIC_SITE_URL` (`apps/web/shared/site.ts`),
never from the request. Pages under the SWR `routeRules` are rendered from a
copy of the request without its Host header, and until 2026-10-02 every cached
page named `http://localhost` as its canonical URL while the uncached ones were
right.

`docker-compose.yml` sets it to `https://${SITE_DOMAIN}`, so the server's
`.env` needs only the `SITE_DOMAIN` it already has for Caddy. The web container
refuses to start in production if the value is missing or is anything but a
bare `http(s)` origin; `docker compose logs web` then names the variable.

## The www host

`www.${SITE_DOMAIN}` is a Caddy site of its own that answers every request
with a permanent redirect to `https://${SITE_DOMAIN}`, path and query kept. It
needs a DNS record (an `A`/`AAAA` to the VPS, or a `CNAME` to the bare domain)
before it can work, and creating that record is an operator step: nothing in
this repository manages DNS.

Caddy obtains certificates with its automatic HTTPS over ports 80 and 443, so
until the record exists the ACME challenge for `www` fails. That failure is
confined to `www`: certificate management runs in the background, the other
hostnames keep their certificates, and Caddy retries with a growing pause (up
to a day between attempts, for up to 30 days); `docker compose logs caddy`
shows the failed attempts. Once the record resolves, the next retry succeeds.
`docker compose restart caddy` asks at once, and is required if the record
arrives after Caddy has stopped retrying.

## Provisioning a new box

`deploy/cloud-init.yaml` is the cloud-config that turns a bare Ubuntu VPS into
one this repository can deploy to: it creates `/opt/unbubble` and
`/opt/unbubble/backups`, gives them to the deploy user, installs Docker,
`rclone`, `jq` and `curl`, and applies the hardening (key-only SSH, ufw,
fail2ban, unattended-upgrades, Docker log rotation, swap). Every script here
assumes all of that already exists.

It is pasted into the provider console at instance creation, so nothing in this
repository ever executes it. `make vps-cloud-init` prints it. After a rebuild,
refresh `DEPLOY_HOST_KEY` (below) before the next release.

## Secrets and authentication

Local `.env.production` is ignored, mode `600`, and is the source for runtime
secret rotation. The VPS copy is the authoritative production file. GitHub
Actions only needs deployment access:

- `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_HOST_KEY`

`DEPLOY_HOST_KEY` is the host's public key as key type and material only, with
no hostname column, because the workflow writes `known_hosts` itself and names
the host from `DEPLOY_HOST`. Refresh it after a VPS rebuild:

```sh
ssh-keyscan -t ed25519 "$PROD_HOST" | awk '{print $2, $3}'
```

Registry access needs no stored credential: the release job authenticates to
GHCR with its own `github.token`, which expires when the job does.

The public site uses the private-alpha Basic Auth account `alpha`. Dagster is
separate at `ops.unbubble.ch` with username `admin` and its own generated
password (`OPS_BASICAUTH_PASSWORD` in the local env file). Umami uses its own
administrator account at `analytics.unbubble.ch`; its collector endpoint is
public so browsers can send events, while the dashboard/API use Umami login.

### The alpha password hash: bcrypt cost 10, not Caddy's default

`ALPHA_BASICAUTH_HASH` is a bcrypt hash at **cost 10**. Caddy's
`hash-password` defaults to cost 14, and Caddy checks the hash on the first
authenticated request after every restart, before it can cache the result.
At cost 14 that check took about 1.2 s on production, so the first reader
after every deploy waited over a second before anything was rendered. At
cost 10 the same first request took 185 ms (production, 2026-10-02). Each step of cost
doubles the work. In Caddy 2.11.3 on a laptop, hashing took about 0.1 s at
cost 10 and about 2.2 s at cost 14.

What cost 10 gives up is resistance to an offline guess if the hash leaks
from the VPS's `.env`. A long random password makes that moot. Cost would
only matter for a password short enough to guess. Every alpha reader types
or stores the password once, so length costs nobody anything:

```sh
openssl rand -base64 24          # the new password; give it to readers, not to git
docker run --rm -it caddy:2.11.7-alpine \
  caddy hash-password --algorithm bcrypt --bcrypt-cost 10
```

`hash-password` reads the password from the terminal without echoing it, so
it never appears in shell history or the process list. Put the `$2a$10$...`
line it prints into `.env.production` as `ALPHA_BASICAUTH_HASH`, run
`make prod-sync-env`, then `make prod-deploy`, which recreates Caddy with the
new value. Neither the password nor its hash belongs in the repository.
Re-hashing the existing password the same way changes nothing for readers.
`OPS_BASICAUTH_HASH` takes the same command; the ops host is used rarely, so
its first-check delay matters less, but nothing is gained by keeping it at 14.

The public statistics page (`/statistik`, decision 0020) is filled by the
daily `reader_stats` asset, which reads Umami with a separate **view-only**
account, never the administrator. To set it up once:

1. In Umami, *Settings → Users*: create `unbubble-stats` with role *View only*.
2. *Settings → Teams*: create a team, add `unbubble-stats` as *View only*,
   and transfer the `unbubble.ch` website to that team. The administrator,
   as team owner, keeps full access; the view-only account can read the
   statistics and cannot rename, change or delete anything (checked
   2026-09-29 against Umami 3.3.1).
3. Set the four `UNBUBBLE_UMAMI_*` variables in `.env.production`
   (`UNBUBBLE_UMAMI_API_BASE=http://umami:3000`, the website id, the account
   and its password) and run `make prod-sync-env`. All four or none: a partial
   set fails at startup.
4. For the link to the full overview, share a Board and set
   `NUXT_PUBLIC_ANALYTICS_SHARE_URL` to its URL, then `make prod-sync-env` and
   `docker compose up -d --no-deps web` on the server. The live one is
   *unbubble.ch – öffentliche Statistik* in `unbubble-team`. Create a board
   inside the team, since the website belongs to the team and a board made in
   a personal account cannot select it.

What a share exposes is not what the board shows. A share hands the viewer a
token for the Umami API, and the API answers anything that token allows,
whether or not a board component asks for it. Checked against Umami 3.3.1 on
2026-09-29:

- **A share with no section list allows every section**, *Sessions* and
  *Realtime* included: a list of individual visits with device, browser and
  city. The share form in the UI sets no section list. Set one explicitly
  through `POST /api/share/id/<shareId>`, with `true` only for the sections
  the board uses. For ours those are `overview`, `events`, `funnels` and
  `goals`; every other section is `false`. After that, `sessions`,
  `session-data` and `realtime` answer 401 to the share token.
- **`allowFilter: false` is not enforced by the API.** It hides the filter
  controls on the share page, but a request carrying `?city=…` is still
  filtered, and `metrics?type=city` still lists cities. Counts by city, browser
  or page are therefore public for anyone who calls the API. The owner accepted
  this for aggregate counts (2026-09-29). The way to remove it at the source is
  a country-only GeoIP database for Umami (`GEOLITE_DB_PATH`), so that no city
  or region is recorded at all.
- **To test a share from outside**, fetch its token from
  `GET /api/share/<slug>` and send it as `x-umami-share-token` **together
  with** `x-umami-share-context: 1`. Without the second header Umami refuses
  every share token with 401, which looks like a well-protected share and
  proves nothing.

The asset runs at 04:40 Zurich time. It also fails red if no page view at all
reached Umami in the previous 24 hours, which is how a tracker blocked by the
site's own CSP now shows up the next morning instead of weeks later.

## Backups and restore

Backups are written to the Infomaniak S3-compatible bucket `unbubble-db` via
rclone crypt. Each set contains application, Dagster, and Umami PostgreSQL
dumps plus `SHA256SUMS`. Upload is verified before retention pruning; the cron
keeps the configured retention window offsite (currently 14 days) and only the
newest `UNBUBBLE_BACKUP_LOCAL_KEEP` sets (default 3) on the VPS, because each
deploy adds a ~1.2 GB pre-migration set and a day-based local window once
filled the disk. Older sets are fetched from the remote with `rclone copy`, as
`make restore-drill` does. The encryption
password is required for restore and must be kept separately from the VPS.

Restore is deliberately an explicit runbook operation. Use
`deploy/scripts/restore.sh` only during a planned incident, after stopping the
writers and confirming the target backup timestamp.

## SSH login alert

`deploy/scripts/ssh-login-alert.sh` runs from the deploy user's crontab every
five minutes (installed by the release) and messages the Telegram chats the
health alerter uses. It lives on the host, not in a container, because the SSH
journal and `authorized_keys` are the host's and a compromised container must
not be able to silence it. It reports two things:

- a key in `authorized_keys` that the previous run did not know, and
- a human key logging in from an address it has not used before.

The first run records what already exists and sends nothing. Logins by the
`github-actions` deploy key are not reported, since GitHub's runners use a new
address every release; that key is therefore watched only for being replaced,
not for being used. After a deliberate key rotation run
`deploy/scripts/ssh-login-alert.sh --reset` on the host. Errors, including a
refused Telegram message, go to `backups/ssh-login-alert.log`; a refused message
is retried on the next run because the journal cursor only advances after the
message went out.

## First-response checklist

```sh
make prod-status
make prod-logs SERVICE=api
make prod-logs SERVICE=dagster-daemon
make prod-backup
```

For a failed release, inspect the failed GitHub Actions job first. Do not run
`docker compose pull` or `docker compose up` manually with `latest`: the pinned
`IMAGE_TAG` and the release verification are what make rollback and auditing
reliable.
