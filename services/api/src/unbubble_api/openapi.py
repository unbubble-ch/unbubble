"""Export the OpenAPI spec to a file.

The spec is committed. CI regenerates it and fails on a diff, which is what
makes the frontend's generated client break when a backend schema changes
(docs/ARCHITECTURE.md 5).
"""

import json
import sys
from pathlib import Path

DEFAULT_OUTPUT = Path("openapi.json")


def main() -> int:
    from unbubble_api.main import create_app

    output = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT
    spec = create_app().openapi()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(spec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
