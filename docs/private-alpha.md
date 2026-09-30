# Private alpha

The private-alpha policy deliberately auto-publishes technically validated
drafts. Model review objections and outages are recorded, not publication
blockers. Explicit operator holds/retractions and invalid generation remain
blocked. The default `reviewed` policy holds every draft for a person instead.

The policy chooses only the publication gate. Which prompts write a story does
not depend on it: the public launch writes with the prompts described under
"Framing workflow" below (decision 0024).

## Local setup

The rehearsal that established this ran against a local Caddy with
`.env.alpha-test`, an ignored mode-600 override carrying a generated login,
bounded batches and a USD 3 daily budget. It has served its purpose and the file
is not part of the release path; `docs/deployment.md` is the current one. The
live alpha login is `alpha` with the password in the server's `.env`, and the
test password is never deployed.

## Operator withdrawal

Feedback is collected offline during the private alpha; there is no feedback
form on the public story page. Operators can withdraw a story inside the
pipeline container:

```sh
python -m unbubble_pipeline.review unpublish STORY_SLUG --note "Reason"
```

Withdrawal retracts the story without deleting synthesis/review history.
Automated triage cannot revive it. No public unpublish endpoint is exposed.

## Framing workflow

Every story, under either policy, uses `framing_evidence` on retrieved source
text, followed by `framing_perspective` for isolated outlet cards and
`synthesis_alpha` (or `debate`, for a story of opinion pieces) for the
comparison/gaps. The latter receives framing observations and sourced
ownership/position context across articles, rather than merely repeating the
language-region map. Static prompt prefixes and language-last rendering retain
cross-language prompt-cache compatibility.

Every permitted article URL is fetched. Free articles use bounded retrieved
text; gated articles use only the publisher-visible headline and public preview.
Oversized or explicitly cut inputs are bounded and marked as truncated. The
evidence scope travels with every perspective and limited cards are labelled in
the frontend. Source completeness is not independently proven. Article findings
remain fallible model inferences. The whole-story reviewer is advisory.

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
