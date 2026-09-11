## What is now true

<!-- One or two sentences. The same register as the commit subject: a
     statement of the new behaviour, not a summary of the diff. -->

## Why

<!-- What was wrong, what it cost, and what you measured if you measured
     anything. Numbers with the corpus size they came from. -->

## Checks

- [ ] `make check` passes
- [ ] If an API schema changed: `make client` was run and `openapi.json` plus
      `apps/web/app/client/` are committed
- [ ] If a rating, outlet or feed changed: the seed row carries its citation or
      its verifying probe
- [ ] If a threshold changed: the number behind it is written down, in the prose
      next to it or in `docs/evaluations/`
- [ ] No full article text is reachable from any API schema or response
