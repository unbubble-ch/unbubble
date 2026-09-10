# Scaleway verifier screening — 6 September 2026

## Recommendation

Qwen3.6-35b-a3b is the best candidate for the next verification pilot, not yet a production-approved choice. Keep DeepSeek as the writer. Do not switch production settings or enable automatic publication on this evidence.

## Method

Four user-specified unique alternatives plus the current DeepSeek baseline. Each received exactly the same two source texts and proposed findings, with thinking disabled and structured JSON output. The fixture contains eight source-checked propositions: four supported and four contradicted. Expected labels never reach the provider. Cases concern SRF's VW report and Watson's EU treaty report; both sources are German. Temperature 0.2, no automatic retries, output ceiling 3,072 tokens per call.

The evaluator's earlier paragraph representation was a mapping serialized with alphabetically sorted keys, causing order 1, 10, ..., 2, ..., 9. This distorted the apparent ending. The first screening round is excluded from rankings. Fixed source representation uses an ordered list, protected by a regression test. Every model was rerun with the corrected, identical prompts.

## Corrected-input results

| Model | Correct verdicts | Estimated USD, two calls | Measured total latency |
| --- | ---: | ---: | ---: |
| deepseek-v4-flash-0731 | 7/8 | $0.002260 | 2.40 s |
| mistral-small-3.2-24b-instruct-2506 | 5/8 | $0.000846 | 3.03 s |
| qwen3.6-35b-a3b | 8/8 | $0.002459 | 4.16 s |
| qwen3.5-397b-a17b | 8/8 | $0.006202 | 10.63 s |
| glm-5.2 | 7/8 | $0.010875 | 5.40 s |

These are verdict-level results, not a general accuracy benchmark. All corrected runs returned structurally valid complete audits with no abstentions. One GLM audit in the discarded first round duplicated a finding ID and was rejected by the gate.

## Important explanation-quality caveat

Both Qwen models rejected the false claim that SRF quotes the company only indirectly. However, Qwen3.6's reason mistakenly calls ordinary attributed speech in paragraphs 5 and 7 a direct quotation. The correct counterevidence is the actual company quotations elsewhere, including paragraphs 8 and 10. Qwen3.5 mentions paragraph 8 correctly but also muddles union attribution and quotation elsewhere in its explanation.

Therefore 8/8 verdicts does NOT mean eight sound explanations. The next test must grade factual support and reasoning summaries as well as verdicts, with held-out French/Italian sources and mixed framing cases. Do not publish the checker explanations.

## Published rates and budgeting

Scaleway's published EUR prices per million uncached input/output tokens, checked 2026-09-06:

| Model | Input EUR/M | Output EUR/M |
| --- | ---: | ---: |
| Mistral Small 3.2 | 0.15 | 0.35 |
| Qwen3.6-35b-a3b | 0.25 | 1.50 |
| Qwen3.5-397b-a17b | 0.60 | 3.60 |
| GLM-5.2 | 1.80 | 5.50 |

Sources: [Scaleway pricing](https://www.scaleway.com/en/pricing/model-as-a-service/) and [supported models](https://www.scaleway.com/en/docs/generative-apis/reference-content/supported-models/). Mistral is not more expensive per token than our existing DeepSeek rate. Qwen3.6 has cheaper input and dearer output, so relative cost depends on the workload.

The application's historical USD ledger uses a fixed 1.25 buffer over these EUR prices, consistent with its existing DeepSeek estimate. This is not a live exchange-rate conversion or invoice total, and cache discounts are not subtracted. Each screening round shared one USD 0.20 conservative reservation across all five models, with the existing USD 0.25 daily guard unchanged.

Corrected round estimate: USD 0.022642.
Discarded input-order round estimate: USD 0.022022.
Combined estimate: USD 0.044664.

## Artifacts and limits

Runner: `services/pipeline/src/unbubble_pipeline/verification_benchmark.py`, deleted on
2026-09-10. It benchmarked `framing_eval`'s evidence audit, which was never wired into
the production synthesis path, and it read the full text of two named stories -- which
the retention job purges after `fulltext_retention_days`, so it would have stopped
working on its own. This report and the raw outputs beside it are the record; recover
the script from git history if the experiment is ever resumed.
Source text is read from local storage and not included in this report. The fixture stores paraphrased observations and expected labels, not source bodies. Source/prompt hashes and raw structured model outputs are saved beside this report.

This small hand-selected diagnostic set was developed after inspecting the failure cases. It is not blind, statistically meaningful, or representative of the full editorial workload. It tests verification, not how well these models would generate article perspectives. Production prompts, models and publication status remain unchanged.

