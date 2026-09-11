"""Kept so the release script reaches the canary after it was quarantined.

`deploy/scripts/deploy-release.sh` runs `python -m unbubble_pipeline.provider_check`
against a freshly started stack. The check itself lives in
`unbubble_pipeline.experiments`, beside the provider question it belongs to.
"""

from unbubble_pipeline.experiments.provider_check import main

__all__ = ["main"]

if __name__ == "__main__":
    raise SystemExit(main())
