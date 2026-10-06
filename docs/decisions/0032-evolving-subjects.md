# 0032 — A subject that keeps producing stories gets one block on the front page

> **Status note, 2026-10-06:** a row is no longer formed only from stories
> that reached the page on their own. Any step on the page anchors its
> subject and brings its latest steps with it ([0034](0034-subjects-anchored-on-a-step.md)).
>
> **Status note, 2026-10-05 (evening):** the band moved from directly after
> the lead to directly under «Breit berichtet», at the owner's request after
> seeing it live. Everything else below stands.

Date: 2026-10-05
Status: accepted. The owner chose every reader-facing point below on
2026-10-05. Supersedes the front-page clause of
[0028](0028-related-stories.md) ("The front page is unchanged. Every story
stays its own card."); the story page's «Vorgeschichte» and «Wie es
weiterging» stay as 0028 built them.

## Context

On 2026-10-05 five of the 34 cards on the front page were about Guy
Parmelin. The owner, reading it: "the titles were almost always very
similar so I had no idea when to click what story and what the difference
would be."

Two of the five were duplicates and were merged
([evaluation](../evaluations/2026-10-05-founding-from-placed-articles.md)).
The other three were correct by the membership rules: the resignation, the
SVP's search for a successor, and an opinion comparison on the succession.
Since check B separates what someone says about an occurrence from what
someone does (0027 question 2), a long-running subject produces a new story
for every step. Each SVP candidate withdrawing is a step, and the
succession runs until December.

0028 linked such stories to each other on the story page and left the
front page alone. The owner reversed that half: "Let's approach this as a
chance — we could have dedicated sections for these kinds of evolving
stories … I think that would be a huge selling point for unbubble."

## Decision

### What the reader sees (the owner's, 2026-10-05)

- **A subject block.** When two or more of the front page's candidate
  stories belong to one subject, they leave the ordinary sections. They
  appear together in one block headed by the subject's name, for example
  «Parmelin-Rücktritt» / «Démission de Parmelin» / «Dimissioni di Parmelin».
- **Directly after the lead.** The lead story is never a member of a block
  shown on the same page.
- **Newest first, each with its date.** All subjects share one band under
  one heading, a row per subject: the name on the left, the stories across
  the row on a hairline with one mark per step (filled for the newest) and
  the date above each headline. On a phone the row becomes a vertical list
  on a left rule. The date is the one 0028 defined: the middle of the
  publication times of the reports in that story's first release.
- **Three steps across, the rest scroll sideways.** This is the one
  exception to the home page's rule that nothing scrolls sideways or hides
  behind an arrow (owner, 2026-09-16), taken by the owner on 2026-10-05 for
  this band only. At four across a step got 170 px and its headline wrapped to
  three lines, and cutting the row at three would hide how the subject began,
  because the row runs newest first. A row holds up to six stories. On a phone
  the steps stack and nothing scrolls.
- **The first design was rejected on sight.** A full-width block per subject,
  the newest story with its abstract and coverage dots, pushed the page's
  first section a screen and a half down; the owner, 2026-10-05: "does not
  look good at all". A row costs about one card's height.
- **A topic page follows in a later pull request.** It is reachable from
  the block's heading and lists every story of the subject, including those
  no longer on the front page.

### How stories become one subject

A subject is proposed by evidence that already exists, and each new link is
confirmed once by a model before it joins two stories:

1. **Follow-up links (0028).** T follows S: same subject.
2. **Placement.** When at least half of a story's founders were placed by
   check B (`commentary` or `same_event`) on a member of a subject, in
   verdicts stored before the founding, the story joins that subject. This
   is how an opinion comparison («Nachfolge von Guy Parmelin im
   Bundesrat») and a cluster of retrospectives join the event they
   discuss.

Both relations are read through merges: a merged story stands for its
keeper.

3. **The subject check confirms each link once.** Check B's `new_event`
   reads "follows from" generously: it joined a mine explosion in the Korean
   demilitarised zone to a North Korean missile test two days later. Before
   a link joins two stories, a model reads both stories' founding headlines
   and answers whether the later one follows from the earlier or continues
   the same matter (`confirm_subject.md`). The verdict is stored per pair in
   `subject_check` and never asked again. The owner chose this on 2026-10-05
   over a manual unlink command; no threshold on the stored evidence
   separated the Korea link, which rested on 1 of 3 founders, from genuine
   ones resting on 1 of 2, 1 of 3 and 1 of 4.

Rules that keep a subject as stable as a story (rule 7):

- **A subject only grows.** A story once in a subject stays in it.
- **Two subjects that a new link connects become one.** The older one
  keeps its identity and name; the newer one is marked as merged into it.
- **A story is in at most one subject.**

### The name

- **Written in each language from that language's headlines** (rule 5).
  For the German name, the model reads the members' published German
  headlines; for the French name, the French ones; for the Italian name,
  the Italian ones. Nothing is translated.
- **Two to four words.** It names the subject, not a verdict and not a
  newsroom's framing, and uses only names that appear in the headlines.
- **Written once,** when the subject first has two published members, and
  never rewritten, so a block's name cannot change under a reader. A
  subject without a name in all three languages is not shown (rule 8).

### What it does not change

- **Which stories reach the page.** The balanced selection, the blind-spot
  floors and the balance dashboard read the same pool as before. A block
  is formed from the stories that are already candidates, and the
  dashboard counts the block's stories among those the page shows.
- **Any story.** A subject is metadata beside its stories. It changes no
  member, slug, URL, release or headline.

## Measured

On production at 2026-10-05 12:30 UTC, over the 204 published stories
founded since 2026-09-28 (183 event, 21 debate):

- **Follow-up links alone: 16 subjects with two or more published stories,
  43 stories in all.** Examples: Parmelin (4), the Tennessee execution
  (4), the Flydubai cockpit attack (4), Cornell (3), the French school
  protests (3), RAF Fairford (3), the AHV financing (3). Read by the
  agent: 15 right, 1 weak (a mine explosion in the Korean demilitarised
  zone linked to a North Korean missile test two days later).
- **The subject check, on the same copy: 35 links asked, 5 refused, all 30
  confirmed links right.** Refused: the Korea pair, the South and North
  Bridge strikes in Kyiv two days apart (0028's one weak link), a drone
  strike on Izmail against an analysis of Russia's tactics, the sixth
  Fairford arrest against the US bombers' withdrawal (a miss), and a
  pension increase against the 13th AHV pension's financing (debatable; the
  same increase was confirmed against the VAT proposal). A refused link
  costs a reader nothing but the grouping: both stories stay on the page as
  cards. 15 subjects, all named in three languages.
- **Placement adds 6 stories, all right:**
  - the two Parmelin opinion comparisons (the succession, and the
    allocation of departments);
  - the death-penalty comparison beside the Tennessee execution;
  - three Swissair-grounding anniversary stories, which become a subject of
    their own.

  The result is the same at a threshold of one third of founders as at one
  half.

## Consequences

- New tables `story_thread`, `story_thread_member` and `subject_check`, and a pipeline asset
  `thread_stories` after `story_gate`, `discover_debates` and
  `link_commentary`. Two new prompts, `confirm_subject.md` and
  `thread_label.md`, are published on `/ai` like the others.
- `HomePage` gains `threads`. `StoryCard` does not change.
- The blocks show the duplicates that remain inside one subject (two
  Tennessee stories called «… löst Debatte über Todesstrafe aus»). Inside a
  block they sit side by side with their dates, which makes them easier to
  spot and merge. Writing each headline to name the step that is new is a
  separate question for the synthesis prompt.
