# Closed questions asked of a decision model

Some decisions in the pipeline are not writing but choosing: whether two
articles report the same occurrence, which kind an article is, how a new
article relates to a running story, whether two stories share a subject. When
the pipeline runs with `decisions_backend = jev`, a TypeSafe Jev decision model
answers them. It writes no text. It is given the articles as data -- headline,
teaser, newsroom, the hours between them, and for the article kind the opening
of the text -- and each question below, and it returns a probability for each
answer.

What happens with those probabilities is decided in code, with thresholds that
are published in `config.py` beside every other threshold: a pair counts as one
occurrence above a fixed probability, and an article kind is used only when
the model is confident and is otherwise asked of the language model whose
prompt is `classify_kind`.

The names in backticks (`{a}`, `{candidate}`, `anchor`, `founding`) point at
parts of the data the question is asked about.

```yaml
same_occurrence:
  type: choice
  instructions: 'How do `{a}` and `{b}` relate? They may be in different languages. Judge
    by concrete identifiers: place, named people, organisation, date.'
  criteria:
    same_occurrence: Both report the very same occurrence (one incident, decision, statement,
      finding or result), with or without updates, new figures or first reactions within about
      two days.
    later_step: 'Same matter, but one reports a later new step: a vote, ruling, arrest, resignation,
      appointment, a renewed attack or new incident, or news more than about two days later.'
    different: Unrelated occurrences, even of the same kind, on the same topic or involving
      the same people.
about:
  type: noul
  instructions: 'Is `anchor` about the occurrence that `{c}` reports: does it report, explain,
    analyse or comment on that same occurrence?'
  criteria:
    'true': '`anchor` is about that occurrence, whether it reports it or argues about it.'
    'false': '`anchor` is about something else, even on the same topic or involving the same
      people.'
kind:
  type: choice
  instructions: Classify the article in `state`. It comes from a Swiss newsroom and may be
    in German, French or Italian. If `opening` is missing, judge from address, headline and
    teaser; when that cannot decide between report and perspective, prefer report.
  criteria:
    report: The article's main job is to tell readers that a concrete occurrence happened
      (a decision, statement, finding, vote, incident, result, publication) and what, who
      and when. Quoted opinions do not change that. An interview whose statement is itself
      the news, or a live ticker about one occurrence, is a report.
    perspective: 'The article argues about, explains or analyses something without reporting
      a new occurrence of its own: commentary, opinion, editorial, column, analysis, essay,
      background, explainer, portrait, review of a book, film or show, satire, a guest piece,
      or an interview about a subject. Address sections such as /meinung/, /opinion/, /kommentar/,
      /chronique/ or labels such as ''Kommentar'' or ''Analyse'' are strong evidence.'
    discard: 'Nothing comparable as a piece of its own: newsletter or briefing entries bundling
      several items, tickers or round-ups of unrelated items, service pieces (how-to, recipe,
      shopping or travel tips, quiz, horoscope), promotions, competitions, event listings,
      subscription appeals, or viral and lifestyle items whose only news is that something
      is being shared online.'
opinion:
  type: noul
  instructions: Does the article in `state` argue a position in the newsroom's or the author's
    own voice?
  criteria:
    'true': 'It argues a position: opinion, commentary, column, editorial, satire, a review
      that judges.'
    'false': It reports, explains or describes without arguing a position of its own.
relation:
  type: choice
  instructions: How does `{candidate}` relate to the occurrence the `founding` articles report?
    Judge by concrete identifiers (place, named people, organisation, date), not by shared
    vocabulary or topic.
  criteria:
    same_event: 'The candidate reports the founding occurrence itself (any language, any update
      or new figure), or a direct reaction to it reported as news within about 48 hours: someone
      said something about it (denial, accusation, demand, praise, condemnation, eyewitness
      account), or its own course continued.'
    new_event: 'The candidate reports a new occurrence on the same subject that follows from
      the founding one: someone did something with consequences of its own (a decision, vote,
      ruling, arrest, charge, lawsuit, poll, study, investigation result), or any news reported
      more than about 48 hours after the founding occurrence.'
    commentary: 'The candidate reports no occurrence of its own and discusses the founding
      occurrence or its subject: opinion, editorial, column, analysis, explainer, background,
      portrait, interview about it.'
    different_event: 'The candidate is about an unrelated occurrence, even of the same kind
      or topic: another incident at another place, another match, a case involving other people,
      a digest or ticker not naming the founding occurrence, or a match report or sport result
      beside a story that is not about that match itself (a protest or incident at the match
      is not the match).'
same_question:
  type: noul
  instructions: Do `{a}` and `{b}` take a position on the same concrete question, one a reader
    could answer yes or no (for example whether a specific bill should pass)?
  criteria:
    'true': Both argue about the same concrete question, whichever side they take.
    'false': They argue about different questions, or one of them argues no concrete question,
      even if the topic is the same.
same_subject:
  type: noul
  instructions: Does `later_story` happen because of `earlier_story`, or continue the same
    matter with the same people, decision or case? Each story is given as the headlines of
    the articles that founded it.
  criteria:
    'true': 'One subject: a reaction, a consequence, the next step in a process, a new finding
      in the same case, a successor search after a resignation, a vote after a proposal, or
      an analysis of the earlier occurrence.'
    'false': 'Two subjects that only share a place, country, institution, party, war or topic
      area: two incidents in one region, two decisions by one body on different matters, two
      attacks on different targets and days.'
```
