"""Shared domain layer for unbubble.ch.

This package is imported by both the Dagster pipeline and the FastAPI read API.
It deliberately separates two worlds (see CLAUDE.md section 2.2):

* ``unbubble_core.models``  -- what is *stored*, including the analysis store.
* ``unbubble_core.schemas`` -- what may be *served*, display-safe only.
"""

__version__ = "0.1.0"
