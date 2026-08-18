# 0003 — mypy over pyright

Date: 2026-08-18
Status: accepted

## Context

CLAUDE.md 10.5 leaves the choice open: either is acceptable, but one must be
picked in Phase 0 and enforced.

## Decision

mypy in strict mode, with the Pydantic plugin enabled.

The deciding factor is that this codebase's typing risk is concentrated in
SQLAlchemy 2.0 declarative models and Pydantic v2 schemas, and both ship mypy
plugins. It also keeps the entire Python toolchain installable through uv with
no Node dependency.

## Consequences

`make types` runs mypy over all three Python packages and CI fails on any
error. Third-party packages without type information are listed explicitly in
`pyproject.toml` rather than silenced globally, so the list stays visible and
shrinks as upstream typing improves.
