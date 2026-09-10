# Reporting a security issue

Please do not open a public issue for anything that could be exploited before
it is fixed.

Report it privately through GitHub's
[security advisory form](https://github.com/joelbarmettlerUZH/perspekt/security/advisories/new),
or by email to kontakt@souverana.ch. Expect an acknowledgement within a few
days; this is a small project, not a staffed security team.

Useful to include: what an attacker can do, how to reproduce it, and which
commit or deployed version you saw it on.

## Scope

The site at unbubble.ch, this repository, and the ingestion pipeline. Findings
about a news outlet unbubble links to belong with that outlet, not here.

Only the current `main` branch is supported. There are no maintained release
branches, so fixes ship forward rather than as backports.

## Out of scope

Reports that a source outlet's own site is misconfigured, missing security
headers that no attack depends on, volumetric denial of service, and automated
scanner output with no demonstrated impact.

## Please do not

Test against unbubble.ch in ways that degrade it for readers, and do not attempt
to reach any news outlet's paywalled content through it. Refusing to circumvent
paywalls is a hard product rule, not an oversight — see section 2.1 of
`CLAUDE.md`. Use a local stack for anything intrusive.
