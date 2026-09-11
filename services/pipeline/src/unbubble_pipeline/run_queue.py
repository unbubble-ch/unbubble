"""The run queue's vocabulary.

Its own module because the two callers must not import each other: the
schedule guard lives beside every asset definition, while `ops` is a CLI that
runs inside a container during a deploy and deliberately imports nothing heavy.
A second copy of the list below is how a schedule stops skipping a state the
ops tool still cancels.
"""

from dagster import DagsterRunStatus

#: A run in any of these states is occupying, or about to occupy, the pipeline.
IN_FLIGHT = (
    DagsterRunStatus.QUEUED,
    DagsterRunStatus.NOT_STARTED,
    DagsterRunStatus.STARTING,
    DagsterRunStatus.STARTED,
    DagsterRunStatus.CANCELING,
)

__all__ = ["IN_FLIGHT"]
