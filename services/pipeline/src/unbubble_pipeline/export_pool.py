"""Kept so `make benchmark-pool` reaches the script after it was quarantined.

The export belongs to a closed decision (`docs/decisions/0002`) and now lives
in `unbubble_pipeline.experiments`; this forwards the invocation path the
Makefile uses rather than making a research move require a Makefile edit.
"""

from unbubble_pipeline.experiments.export_pool import main

__all__ = ["main"]

if __name__ == "__main__":
    raise SystemExit(main())
