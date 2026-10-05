# 0028 — A story names the story it follows, and the stories that follow it

> **Status note, 2026-10-05:** the front-page clause below ("The front page
> is unchanged") is superseded by [0032](0032-evolving-subjects.md): stories
> of one subject now render as one block after the lead. The story page is
> as this record describes.

Date: 2026-10-03
Status: accepted. The owner chose the reader-facing form on 2026-10-03; the
mechanism below is built on branch `related-stories`.

Answers question 2 of [0021](0021-story-coherence.md) and builds the
`related` link that [0011](0011-track-then-discover.md) deferred and
[0022](0022-confirm-membership.md) and [0027](0027-one-story-per-occurrence.md)
(question 2) assumed.

## Context

Since 0011 a new step on a subject becomes a new story, and since 0022 check
B says so explicitly: an article proposed for an open story S that reports a
new occurrence following from S is called `new_event`, stays out of S, and
may found a story T of its own. That is the right membership. To a reader it
is still one subject on several pages that do not mention each other: the
Parmelin resignation and the race for his seat, the failed Pike execution
and the lawyers' complaint two days later.

## Decision

### What the reader sees (the owner's, 2026-10-03)

- A story is linked to the earlier story it follows, and to the later
  stories that follow it.
- **The story page only.** It lists the predecessor under «Vorgeschichte» /
  «Ce qui a précédé» / «Gli antefatti» and the follow-ups under «Wie es
  weiterging» / «La suite» / «Come è proseguita», each with its headline in
  the reader's language, a date and a link. The labels were written in each
  language, not translated. The block sits after the articles, which stay
  the page's main way out.
- **The front page is unchanged.** Every story stays its own card. 0021's
  proposal to show only the newest story of a chain was not taken.

### How a link arises

T follows S when one of T's **founding reports** was called `new_event`
against S by check B, in a verdict stored before T was founded. The verdicts
already exist (`attachment_check`), so the link costs no model call.

- **Founding reports only.** A founder is what check A confirmed as T's
  occurrence, and check B judges reports when it tracks (0023). An article
  attached to T later says nothing about where T came from.
- **Both cases the owner named are one rule.** An article check B called a
  new step that then founds T, and a founding cluster some of whose members
  check B called a new step, are the same query on T's founders.
- **One predecessor.** When the founders point at several stories, the one
  most of them point at wins; a tie goes to the newer, the nearer step. A
  retracted story is no candidate, because it leads nowhere.
- **Recorded once.** `story_gate` writes the row (`story_follow_up`) in the
  run that founds T. It is never replaced, so a page's «Vorgeschichte» cannot
  move to another story later. The row also keeps how many of T's founders
  pointed at S, so a link resting on one founder of eight can be told apart
  when its precision is measured again.

### What is shown, decided when the page is read

The row records the stories as they were at founding.
`unbubble_core.follow_ups` reads it through what happened since, so no
merge or retraction has to rewrite a link:

- a merged story stands for its keeper;
- only published stories are named, and a candidate's link appears once it
  publishes;
- a story is never named on its own page, which happens when a follow-up is
  merged into its predecessor;
- a predecessor was founded before the page's story and a follow-up after
  it, so a merge into an older keeper cannot reverse a link;
- at most three follow-ups are named, the newest, in order of founding.

The date beside a headline is the middle of the publication times of the
reports in that story's first release, not `first_published_at`. That
column is the earliest member ever. It put 26 September on the Parmelin
resignation of 2 October, because a chronicle published days before the
announcement had joined.

### Rule 7

A link is metadata beside two stories. It changes neither story's members,
counts, slug, URL nor releases. The headlines and dates it shows come from
the linked stories' own published releases. A follow-up appearing on a
published page is the same kind of change as a merged slug starting to
redirect: additive, and caused by another story becoming public, never by
rewriting this one.

## Measured

On a copy of production taken 2026-10-03 at 09:30 UTC, over the 116 event
stories founded since stage 2 went live (2026-10-01 06:25 UTC), with
`ops link-follow-ups`:

- **15 links.** 31 stories had a founding report called `new_event`
  against an earlier story. 16 of those pointed only at stories retracted in
  the alpha reset (0026), and none of the 16 had a live story to fall back
  on.
- **11 are shown.** The other 4 are follow-ups an operator has since merged
  into their predecessor, as 0027's operator list proposed. Each of those
  links was right; it is hidden because the two pages are now one.
- **Read by the agent, all 15:** 14 genuine follow-ups, 1 weak, 0 wrong.
  - Genuine: Parmelin's resignation → the SVP's succession race (two
    stories, one merged) → whether Beat Jans changes department; the
    Flydubai cockpit attack → the co-pilot «endoctriné», his transfer, his
    earlier security rating, the prosecutor's axe finding (two shown, two
    merged); RAF Fairford → the sixth arrest; Trump's call for Europe's
    diesel reserves → the G7 release; Cornell → New York's special
    investigator; the French school protests → the next day's hardening
    (merged) and Friday's blockades; Christa Pike → her lawyers' complaint;
    the Thuringia AfD debate → the expert hearing.
  - Weak: a Russian strike on Kyiv's South Bridge → a strike on the North
    Bridge two days later. A new strike in the same campaign, linked as its
    sequel.
  - The AfD pair is also on 0027's merge list as a possible duplicate; as a
    link it is right either way.
- Running the command a second time wrote nothing.

## Consequences

- New table `story_follow_up` (migration `3c7a9e1f5b20`). `StoryDetail`
  gains `follows` and `followed_by`; `StoryCard` and the front page do not
  change.
- `story_gate` reports `follow_ups_linked`.
- Stories founded before the deploy are linked by
  `ops link-follow-ups --apply`, after a dry run. It reads only stored
  verdicts, so it finds nothing before 2026-10-01 06:25 UTC, which is its
  default start.
- Check B's bias that 0022 and 0027 recorded, calling a third party's
  same-cycle reaction a `new_event`, now produces a linked follow-up instead
  of two unrelated cards. That is better, not a fix: such a reaction should
  be a member. A prompt revision is still 0027's question 2.
- A follow-up whose founders were never proposed to the older story (0027,
  question 3) gets no link, because no verdict exists. No extra model call
  was added to find one.
