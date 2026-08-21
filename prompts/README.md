# Prompts

Prompt files are versioned artefacts, not string literals in code.

`unbubble_core.llm.prompts.load_prompt` returns the template together with a
sha256 prefix, which is written to `synthesis.prompt_version`. That means:

* every synthesis row records exactly which prompt produced it;
* improving a prompt ships as a **new file** (`synthesis_v2.md`) and a backfill
  that generates version n+1, leaving version n and its reviews intact;
* whether v2 actually beat v1 is decided by the review scores in
  `synthesis_review`, not by how the new prompt reads.

Never edit a prompt file in place once it has produced published output.
