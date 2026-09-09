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

## Operator withdrawal

Feedback is collected offline during the private alpha; there is no feedback
form on the public story page. Operators can withdraw a story inside the
pipeline container:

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

Every permitted article URL is fetched. Free articles use bounded retrieved
text; gated articles use only the publisher-visible headline and public preview.
Oversized or explicitly cut inputs are bounded and marked as truncated. The
evidence scope travels with every perspective and limited cards are labelled in
the frontend. Source completeness is not independently proven. Article findings
remain fallible model inferences. The existing whole-story reviewer is advisory;
the experimental per-card repair/verifier workflow is not an automatic gate.

## Current production state

The application is deployed on the Infomaniak VPS through GitHub Actions. A
fresh release runs provider contract checks against Scaleway, OVHcloud, and
Infomaniak, creates a verified S3 backup, migrates, seeds, starts the stack,
and verifies readiness. The private-alpha policy auto-releases technically
valid stories; model review is advisory unless a mechanical guardrail or
operator hold blocks publication.

The public site, Dagster operations UI, and Umami analytics are all protected
appropriately. The story page has no online feedback form: private-alpha
feedback is gathered offline and operators use the review tools for withdrawal.

Infomaniak's Swift-backed S3 compatibility does not support bucket lifecycle or
versioning semantics reliably. The backup job therefore prunes only the
dedicated `unbubble-db` prefix after a verified upload, using the configured
retention window.

Runtime provider keys, database password, backup credentials and auth hashes
belong in the protected server environment file. GitHub needs deployment SSH
credentials (`DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`,
`DEPLOY_HOST_FINGERPRINT`), not the model-provider keys. Review the release and
backup scripts together before executing them against the VPS.

The deployment runs `configure-backup-remote.sh` before every release backup.
It reads the S3 keys and generated crypt password from `.env`, writes rclone's
mode-600 config, and verifies both the plain and encrypted remotes without
logging secrets. See [`docs/deployment.md`](deployment.md) for the current
release and operations workflow.
