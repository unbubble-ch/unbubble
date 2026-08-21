# 0001 — Record decisions as files in the repo

Date: 2026-08-18
Status: accepted

## Context

unbubble is a media-criticism product. Its central argument to readers and to
publishers is that the whole pipeline is inspectable. That argument is weaker
if the reasoning behind the pipeline lives in someone's memory.

Several choices are also explicitly open at hand-over (CLAUDE.md section 10)
and will be decided by measurement rather than by preference.

## Decision

Every non-obvious technical decision gets a numbered file here: the context,
the decision, and what it costs. Records are append-only. A reversed decision
gets a new record that supersedes the old one.

## Consequences

Decisions become reviewable by a lawyer, a journalist or a future contractor
without reading the code.
