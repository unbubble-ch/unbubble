# Cognitive complexity, and why the dashboard is green

A fresh analysis of this repository reported 218 findings. Most were fixed.
Twenty-three are declined as wrong for this code, each with its reason in
[`exceptions.json`](exceptions.json). The last category is different from both
and is worth explaining, because otherwise a green dashboard looks like a
dashboard nobody reads.

## What happened

Forty Python functions in product code exceeded the cognitive-complexity
threshold of 15. Eighteen were refactored. Each one was proved
behaviour-identical rather than argued to be: the pre-change module was loaded
beside the working copy and both were run over randomised or exhaustive inputs,
comparing side effects as well as return values. The reranker's checkpointer
was compared on its sequence of writes and commits, the commentary linker on
its reranker call log, the health and status reports on their query traces.

The remaining thirty-one were read and left. They are **accepted** in
SonarQube, not ignored by a rule filter, and the difference matters:
acceptance applies to one finding on one function. A new over-complex function,
or a rewrite of one of these, raises a fresh finding that nobody has accepted.
The rule keeps working.

## Why those thirty-one

Three shapes, none of which a helper improves.

**A sequence of independent checks.** `validate_synthesis` is ten of them at
nesting level zero or one, and each carries a paragraph recording the
production failure that bought it: the model copying an example sentence out of
the prompt, a real quote moved from one newsroom to another, a headline naming
an outlet that never covered the story. Splitting it produces ten one-line
functions and a caller that no longer reads as the checklist it is.

**A tally.** The balance scope and the coverage description walk articles and
count. Every useful extraction needs six or seven mutable accumulators passed
in and out, which is more machinery than the loop it replaces.

**A documented pipeline.** The front-page assembly is a numbered sequence whose
comments explain why the steps are in that order. Hoisting a step separates the
loop from the paragraph justifying it.

The residue inside functions that *were* refactored is inherent too: an O(n²)
pair scan, and ladders of guards that each carry a measured rationale.

Out of scope entirely: `tools/`, which holds one-off builders whose output is
committed, and `unbubble_pipeline/experiments/`, which is frozen research whose
numbers are cited in decision records 0002 and 0007.

## Reproducing this on your own server

Acceptances live in the SonarQube database, not in this repository, so a fresh
server shows all thirty-one again after its first scan. That is the honest
default: you should decide for yourself rather than inherit a green light.

To re-apply this review's decision:

```sh
./deploy/sonarqube/accept-complexity.sh
```

Read the list it prints. If a function in it has since been rewritten, do not
accept it blindly: the finding is about the code as it stands today.
