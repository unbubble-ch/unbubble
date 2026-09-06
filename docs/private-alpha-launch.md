# Private-alpha launch rehearsal

The private-alpha policy deliberately auto-publishes technically validated
drafts. Model review objections and outages are recorded, not publication
blockers. Explicit operator holds/retractions and invalid generation remain
blocked. The default `reviewed` policy is unchanged.

## Local setup

Provider credentials remain in `.env.production`. `.env.alpha-test` is an
ignored, mode-600 local-only override with a generated login, policy switches,
bounded batches and a USD 3 daily model budget. Never deploy that test password.
Username: `alpha`; password: the `ALPHA_TEST_PASSWORD` entry in that file.

```sh
docker compose --project-name unbubble-prod-local \
  --env-file .env.production --env-file .env.alpha-test \
  -f docker-compose.yml up -d --no-build api web caddy dagster-code dagster-webserver
```

Open https://localhost (local Caddy certificate requires local trust or a browser
exception). Both the site and `/api` are protected. API/web/Dagster have no host
ports; existing local database/vector ports are loopback-only. The daemon is
deliberately not started during this bounded rehearsal.

## Tester feedback and operator withdrawal

The story-page feedback form records the exact synthesis language/version. It
does not take an article offline. Operators can inspect feedback and withdraw a
story inside the pipeline container:

```sh
python -m unbubble_pipeline.review feedback
python -m unbubble_pipeline.review unpublish STORY_SLUG --note "Reason"
```

Withdrawal retracts the story without deleting synthesis/review history.
Automated triage cannot revive it. No public unpublish endpoint is exposed.

## Framing workflow

Private alpha uses `framing_evidence_v2` on retrieved source text, followed by
`framing_perspective_v2` for isolated outlet cards and `synthesis_alpha_v1` for
the comparison/gaps. The latter receives framing observations and sourced
ownership/position context across articles, rather than merely repeating the
language-region map. Static prompt prefixes and language-last rendering retain
cross-language prompt-cache compatibility.

Teaser-only, oversized and detected excerpt-plus-related-links inputs do not
get full-text framing cards. Other sources can still support the story. Source
completeness is not independently proven; the excerpt detector is deliberately
narrow. Article findings remain fallible model inferences. The existing
whole-story reviewer is advisory; the experimental per-card repair/verifier
workflow is not an automatic gate.

## Remaining VPS work

Local verification on 2026-09-06: fresh retrieval plus extraction/framing,
three-language synthesis and auto-release succeeded on the Volkswagen story.
All three version-3 syntheses passed technical validation. NZZ cards were
omitted for insufficient source scope. Qwen's advisory objection was retained
without blocking release. Recorded model cost estimate: USD 0.1047 (not an invoice).

Unauthenticated site/API returned 401; authenticated page/API returned 200.
Chromium rendered the story without JavaScript errors and submitted feedback
(201), verified in the database. Missing feedback CSRF header returned 403.
A disposable complete story returned 200 before operator retraction and 404
afterward. Both rehearsal fixtures were retained as retracted audit records.
Python tests, type checks and the production container builds passed; eight
environment-dependent tests were skipped. This is a bounded story rehearsal,
not a fresh full-feed/embedding/clustering run or unattended scheduler soak test.

Infomaniak's Swift-backed S3 compatibility does not support bucket lifecycle or
versioning semantics reliably. The backup job therefore prunes only the
dedicated `unbubble-db` prefix after a verified upload, using the configured
retention window.

No VPS deployment has been performed in this rehearsal. Next: confirm private
login choice and hostnames, provision Infomaniak S3, configure encrypted backups,
prove a restore, then deploy a committed image SHA using GitHub Actions. Configure
monitoring and rehearse scheduled Dagster runs before inviting testers.

Runtime provider keys, database password, backup credentials and auth hashes
belong in the protected server environment file. GitHub needs deployment SSH
credentials (`DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`,
`DEPLOY_HOST_FINGERPRINT`), not the model-provider keys. Review the release and
backup scripts together before executing them against the VPS.

The deployment runs `configure-backup-remote.sh` before the first backup. It
reads the S3 keys and generated crypt password from `.env`, writes rclone's
mode-600 config, and verifies both the plain and encrypted remotes without
logging secrets.
