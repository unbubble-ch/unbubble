"""``python -m unbubble_pipeline.review`` -- kept working, handled by the CLI.

The Makefile and `docs/private-alpha-launch.md` invoke this path, so it stays;
the parsing lives in `unbubble_pipeline.cli` so there is one place that decides
what `approve` and `--note` mean.
"""

import sys

from unbubble_pipeline.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["review", *sys.argv[1:]]))
