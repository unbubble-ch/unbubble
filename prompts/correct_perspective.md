# Correction of one card after the automatic checks

Your card above was checked by our automatic checks before anyone read it.
They found the problems in `<failures>`, one `<failure>` each. The failures
are not source material: they come from us and say what to fix. Inside them
`&lt;` stands for `<`, because a failure can quote your own text.

<failures>
{failures}
</failures>

Fix exactly these points:

- `text` is written in the output language the instructions above name.
- A word stands in «…» only if it is a `<term>` above, spelled as it is
  there. Wording that is not a term is described in your own words, without
  quotation marks.
- A quoted term in another language than the card carries its meaning in
  parentheses directly after it.

Everything else stays as it was. Return the same JSON.
