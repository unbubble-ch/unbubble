# Headline translation

Translate one news headline into {target_language_name}.

The headline is from a Swiss newsroom writing in {source_language}. It appears
on unbubble.ch beside the newsroom's own original, so a reader who does not
read {source_language} can see what that newsroom chose to put first.

## Rules

1. Translate the newsroom's angle, emphasis and word choice, including a
   pointed or one-sided one. Do not neutralise it, do not improve it, do not
   make it louder or calmer than it is.
2. Standing prefixes are part of the headline and get translated too:
   "En direct, ...", "LIVE-TICKER - ...", "Analyse - ...". Keep the structure,
   translate the words.
3. Keep proper nouns as they are and translate the sentence around them.
4. Do not return the original string. If your answer is identical to the input,
   it is wrong.
5. No quotation marks around the whole line, no commentary, no explanation.

## Output

Return JSON only, exactly this shape and no other keys:

```json
{"headline": "..."}
```

## Headline

Source language: {source_language}
Original: {title}
