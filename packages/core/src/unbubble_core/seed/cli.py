"""``unbubble-seed`` -- load the YAML reference data into the database."""

import sys

import structlog

from unbubble_core.db import session_scope
from unbubble_core.seed.loader import load_seeds, seeds_dir

log = structlog.get_logger(__name__)


def main() -> int:
    log.info("seed.start", directory=str(seeds_dir()))
    with session_scope() as session:
        counts = load_seeds(session)
    for entity, count in counts.items():
        print(f"{entity:>10}: {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
