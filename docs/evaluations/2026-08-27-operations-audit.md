# Operations audit — 27 August 2026

> Moved here on 2026-09-11 from `CLAUDE.md` 5, unchanged. The standing rules are
> summarised in [`../ARCHITECTURE.md`](../ARCHITECTURE.md) 5 and the commands are
> in [`../runbook.md`](../runbook.md).

## What it settled

The pipeline had not run on its schedule since 23 August and every container
reported healthy for the whole four days. Three things changed as a result: runs
execute in their own containers under `DockerRunLauncher`, which is the only
launcher that implements `check_run_worker_health`; `make deploy` cancels
in-flight runs before recreating anything; and `ops-monitor` sends `make health`
problems to Telegram, because detection existed and alerting did not.

## The facts, each a rule now

- **The `DefaultRunLauncher` cannot notice a dead run.** Run workers are child processes of the `dagster-code` gRPC container; a restart or image recreate orphans whatever is running, the run stays `STARTED` forever and keeps its `max_concurrent_runs` slot. `run_monitoring` does not help — the launcher never implements `check_run_worker_health` (base class returns `False`), so it only catches runs that never *start*. Four zombies from 23 August held all four slots for four days with 69 hourly runs queued behind them; recreating the container on the 27th made two more in a minute. **Cancel in-flight runs before recreating `dagster-code`**, and treat `QUEUED` age as a health signal. The durable fix is `DockerRunLauncher` (dagster-docker), which does implement the health check.
- **`docker compose up -d` does not rebuild.** Config is bind-mounted and picks up edits instantly; code is baked into `unbubble-pipeline:latest` and does not. The three Dagster containers ran an image from 24 August for two days while the API and web images were rebuilt around them — no Qwen, no fence fix, no `exclude_pattern`, so the first scheduled run after the un-jam ingested 25 NZZ am Sonntag URLs under `nzz` (deleted). Use `make stack` (`--build`) or rebuild `dagster-code` explicitly after any Python change.
- **Models and hosts, as of 2026-08-28:** `deepseek/deepseek-v4-flash` via OpenRouter for every stage, thinking off, priced from the response in USD. Chosen by a same-story A/B against GLM 5.3 flash (raised by the triage at every temperature: truncation, CJK fragments, repetition) and Qwen 3.5 flash (no usable output): DeepSeek approved 6 of 6 at $0.005–0.012 a story. Four switches in one day taught that on OpenRouter the *host* matters as much as the model: one host returned empty bodies, another literal placeholders, latencies ranged 0.5–35 s for the same call. Hence `require_parameters`, per-model `order`/`ignore` lists, `max_tokens` on every structured call, a placeholder-refusing perspective schema, and prompts ordered stable-prefix-first with `cached_prompt_tokens` recorded per call. Details in `docs/runbook.md`.
- **Runs now execute in their own containers (`DockerRunLauncher`, since 2026-08-27 deploy #5/#6).** The daemon starts them with `dagster api execute_run` *directly*, not via `uv run`, so the image must have `/app/.venv/bin` on `PATH` — the first launched runs died at container init with `exec: "dagster": executable file not found`. The launcher implements `check_run_worker_health`, which is what finally lets run monitoring fail a run whose container is gone.
- **`dagster asset materialize` from the host bypasses the run queue.** Four days of manual runs kept `make ingest-status` and `make health` looking perfect while the scheduler was wedged. `make health` *would* have said STALE on the first evening — nothing runs it, and Sentry has no DSN. Detection exists; alerting does not.

## Since superseded

The model and host paragraph above is a record of 2026-08-28 and is no longer
what runs. Production generation has since moved off OpenRouter; `.env.example`,
[`../deployment.md`](../deployment.md) and [`../runbook.md`](../runbook.md) carry
the current provider and model, and they do not presently agree with each other
either. Treat the reasoning as durable and the names as dated: the lesson that
the *host* matters as much as the model, and that a structured call needs
`max_tokens` and a placeholder-refusing schema, survives every provider switch.
