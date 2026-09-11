"""Dagster code location for unbubble.ch.

The workload is a scheduled, dependency-ordered, retryable batch pipeline, so
it is modelled as assets rather than tasks. Backfills are used constantly
during tuning -- "re-cluster last week with a new threshold" is a first-class
operation here, not a script someone writes by hand (docs/ARCHITECTURE.md 4.1).
"""

__version__ = "0.1.0"
