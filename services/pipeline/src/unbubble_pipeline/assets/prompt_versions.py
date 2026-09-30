"""The prompt files, as observable source assets.

A prompt file is an *input* to the synthesis assets in exactly the way a source
table is an input to a pipeline, and its sha256 is already what
`synthesis.prompt_version` records (docs/ARCHITECTURE.md 7.4). Telling Dagster the same
fact closes the gap between "a prompt changed" and "the orchestrator knows":
editing a prompt now marks the dependent asset unsynced in the UI, and any
automation condition that keys on staleness fires without anybody remembering to
trigger a backfill by hand.

Two assets rather than one, because the two stages read different files. Stage 1
runs a 70B extraction per *article*, so marking it unsynced whenever the
synthesis prompt changes would be an expensive lie -- and a false staleness
signal is worse than none, because it teaches you to ignore the real one.

The database selection and this observable source use the same combined prompt
version. A change to either Stage 2 prompt therefore both appears as stale in
Dagster and selects the affected stories for re-synthesis.
"""

from dagster import DataVersion, observable_source_asset

from unbubble_core.llm.prompts import load_prompt
from unbubble_pipeline.synthesis import stage1, stage2

GROUP = "synthesis"


def _digest(*names: str) -> DataVersion:
    """One version over several prompt files, in the order given.

    The names come from the stage modules rather than being written out here,
    so pointing a stage at a different prompt file cannot leave this watching
    a file the pipeline no longer reads.
    """
    return DataVersion("+".join(load_prompt(name)[1] for name in names))


@observable_source_asset(group_name=GROUP)
def extract_prompt() -> DataVersion:
    """Stage 1's prompt. Changing it invalidates every article extraction."""
    return _digest(stage1.PROMPT)


@observable_source_asset(group_name=GROUP)
def synthesis_prompt() -> DataVersion:
    """Stage 2's prompts -- the main call, the per-newsroom paragraphs and the
    framing findings those paragraphs are written from.

    All of them, because a synthesis is not complete without its perspectives:
    an empty Perspektiven section is a hard validation failure, so a change to
    any of the files changes the artefact.
    """
    return DataVersion(stage2.current_prompt_version())
