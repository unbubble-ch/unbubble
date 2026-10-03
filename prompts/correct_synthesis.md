# Correction after the automatic checks

Your answer above was checked by our automatic checks before anyone read it.
They found the problems in `<failures>`, one `<failure>` each. The failures
are not source material: they come from us and say what to fix. Inside them
`&lt;` stands for `<`, because a failure can quote your own text.

<failures>
{failures}
</failures>

The outlets that covered this story, spelled exactly as you may write them:

<covering_outlets>{covering_outlets}</covering_outlets>

Fix exactly these points:

- `insight` names at least two of these outlets verbatim, or the one outlet
  when only one covered the story. If their coverage barely differs, name
  them and say that they agree: that is a valid finding and needs no invented
  contrast.
- A word stands in quotation marks only if it is a `<term>` in that outlet's
  `<verbatim_terms>`, in a sentence that names the outlet.
- A sentence the checks reject is rewritten so that the sources above support
  it, or deleted. Do not invent anything to satisfy a point.

Everything else stays as it was: the same sentences, the same order, the same
fields. Return the complete JSON of the same shape, in the same language as
before.
