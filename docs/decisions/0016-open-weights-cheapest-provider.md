# 0016 — Open weights, cheapest provider; the sovereign stack is traded away

Date: 2026-09-16
Status: accepted

## Context

`product.md` 1.3 lists "Swiss sovereign stack" as a binding design constraint:
"Apertus (Swiss open LLM, Apache 2.0) for all generation, Infomaniak for
hosting and inference, data stays in Switzerland." `product.md` 1.1 names it as
one of four differentiators, and `legal.md` 88 puts it in the letter we intend
to send publishers: "we send readers to your best work, built on the Swiss
sovereign stack."

None of that has been true since generation moved to DeepSeek. Decision 0007's
status note recorded the gap and said explicitly that the trade "has not been
written down anywhere as a decision". This is that record, written now because
`/ai` states the position publicly, and a public page must not be the only
place a constraint was quietly dropped.

## Decision

**Open weights are the constraint; Swiss hosting is not.** We use only models
whose weights are openly licensed and which several providers serve. That is
what keeps the choice reversible: the provider is configuration, and moving
does not change what the site says.

Within that constraint we take the cheapest provider for this workload. Today
that is DeepSeek's own API, because its automatic prompt cache serves the
largest part of our spend: our instructions are long and change little between
calls, and 72 % of prompt tokens were served from cache in the last 30 days.
The page prices the same tokens against Qwen3.5-122B on a Swiss endpoint with
no cache so the size of that difference is visible rather than asserted.

The order of events matters and is stated on the page: Apertus was tried first
and was not good enough for this task. The open ecosystem was surveyed after
that, not instead.

**What this costs us.** Processing no longer happens in Switzerland, and
article full text is sent to a provider outside it. For a product whose
legitimacy argument is provenance, that is a real loss and not a technicality.

## Consequences

- `product.md` 1.1 and 1.3.5 are corrected: the constraint is open weights and
  a replaceable provider, with the sovereignty loss stated rather than implied.
- `legal.md` 88's publisher pitch drops the sovereign-stack clause. It would
  have gone out in writing to the newsrooms we cover, and it was false.
- `project-status.md` 67 and `roadmap.md` 487 still plan an announcement on
  "the Apertus/sovereign angle". That press hook no longer exists in the form
  written; the launch copy needs a different one, and that is left open here
  rather than invented.
- `/ai` carries the whole argument in three languages, including the loss.
  Nothing in this record is more candid than the page.
