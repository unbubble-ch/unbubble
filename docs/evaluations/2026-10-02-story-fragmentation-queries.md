# Queries behind the 2026-10-02 story-fragmentation evaluation

Read-only, run on production inside `BEGIN TRANSACTION READ ONLY ... ROLLBACK`. The run-timing query goes to the `unbubble_dagster` database, the rest to `unbubble`. Markdown because `*.sql` is ignored in this repository, which keeps database dumps out.

```sql
-- Read-only queries behind docs/evaluations/2026-10-02-story-fragmentation.md.
-- Each ran on production inside BEGIN TRANSACTION READ ONLY ... ROLLBACK.

-- ==== members: the five Parmelin stories and their members ====
select left(s.slug,20) story, to_char(sa.added_at,'HH24:MI:SS') added, to_char(a.published_at,'HH24:MI') pub, a.kind, a.is_syndication_primary prim, o.slug outlet, a.language lang, left(a.title,70) title, left(a.id::text,8) aid
from story s join story_article sa on sa.story_id=s.id join article a on a.id=sa.article_id join outlet o on o.id=a.outlet_id
where s.created_at > '2026-10-02' and s.slug like '%parmelin%' order by s.created_at, sa.added_at, a.published_at;

-- ==== checks: check B and founding-check verdicts on them ====
\echo ATTACHMENT_CHECK on parmelin stories
select left(s.slug,28) story, to_char(ac.created_at,'HH24:MI') at, ac.relation, o.slug outlet, a.kind, left(a.title,55) title, left(ac.reason,140) reason
from attachment_check ac join story s on s.id=ac.story_id join article a on a.id=ac.article_id join outlet o on o.id=a.outlet_id
where s.slug like '%parmelin%' and s.created_at>'2026-10-02' order by s.created_at, ac.created_at;
\echo FOUNDING_CHECK rows for parmelin articles
select to_char(fc.created_at,'HH24:MI') at, left(fc.founders_key,8) fkey, fc.relation, o.slug outlet, left(a.title,60) title, left(fc.reason,120) reason
from founding_check fc join article a on a.id=fc.article_id join outlet o on o.id=a.outlet_id
where fc.created_at>'2026-10-02' and (a.title ilike '%parmelin%' or a.teaser ilike '%parmelin%') order by fc.created_at;
\echo CLUSTER_CHECK rows involving parmelin articles
select to_char(cc.created_at,'HH24:MI') at, left(cc.member_key,8) k, cardinality(cc.member_ids) n, jsonb_array_length(cc.events::jsonb) nev, cardinality(cc.unrelated) nun, left(cc.events::text,300) ev
from cluster_check cc where cc.created_at>'2026-10-02' and exists (select 1 from article a where a.id = any(cc.member_ids) and a.title ilike '%parmelin%') order by cc.created_at;

-- ==== cc: check A verdicts on clusters holding Parmelin articles ====
select to_char(cc.created_at,'HH24:MI') at, left(cc.member_key,8) k, cardinality(cc.member_ids) n, jsonb_array_length(cc.events::jsonb) nev, cc.unrelated::text unrel,
  (select string_agg(e->>'label' || ' [' || jsonb_array_length(e->'article_ids') || ']', ' || ') from jsonb_array_elements(cc.events::jsonb) e) events
from cluster_check cc where cc.created_at>'2026-10-02' and exists (select 1 from article a where a.id = any(cc.member_ids) and (a.title ilike '%parmelin%' or a.teaser ilike '%parmelin%')) order by cc.created_at;

-- ==== core_synth: syntheses, reviews, releases and commentary of the five ====
\echo SYNTHESES of all parmelin stories
select left(s.slug,30) story, to_char(y.created_at,'HH24:MI:SS') at, y.language, y.version, y.source_revision rev, y.status, y.release_id is not null rel,
  (select string_agg(coalesce(r.verdict,'-')||':'||r.reviewer||'@'||to_char(r.created_at,'HH24:MI'),' ') from synthesis_review r where r.synthesis_id=y.id) reviews,
  left(coalesce(y.validation_report::text,''),80) val
from synthesis y join story s on s.id=y.story_id where s.slug like '%parmelin%' and s.created_at>'2026-10-02' order by s.created_at, y.created_at;
\echo STORY revisions now
select slug, source_revision, status, published_release_id is not null from story where slug like '%parmelin%' and created_at>'2026-10-02';
\echo RELEASES
select left(s.slug,30), r.version, r.source_revision, to_char(r.created_at,'HH24:MI') from story_release r join story s on s.id=r.story_id where s.slug like '%parmelin%' and s.created_at>'2026-10-02' order by s.created_at, r.version;
\echo COMMENTARY links on parmelin stories
select left(s.slug,30), to_char(c.added_at,'HH24:MI') at, o.slug, left(a.title,50) from story_commentary c join story s on s.id=c.story_id join article a on a.id=c.article_id join outlet o on o.id=a.outlet_id where s.slug like '%parmelin%' and s.created_at>'2026-10-02' order by s.created_at, c.added_at;

-- ==== runs: ingest and synthesis run timings (database unbubble_dagster) ====

select pipeline_name, status, to_char(to_timestamp(start_time) at time zone 'UTC','MM-DD HH24:MI:SS') st, to_char(to_timestamp(end_time) at time zone 'UTC','HH24:MI:SS') en, round(((end_time-start_time)/60.0)::numeric,1) mins
from runs where to_timestamp(start_time) > '2026-10-02 07:00+00' and pipeline_name in ('ingest','synthesise') order by start_time;

-- ==== dups2: founding reports check B had already placed on an older story ====
-- Per story founded since stage 2: founding primary reports, and how many of
-- them check B had already placed on an older story (commentary or same_event)
-- before this story was founded.
with st as (
  select s.id, s.slug, s.status, s.created_at from story s
  where s.created_at >= '2026-10-01 06:25+00' and s.kind = 'event'
), founders as (
  select sa.story_id, a.id article_id, a.kind from story_article sa join st on st.id = sa.story_id join article a on a.id = sa.article_id
  where a.is_syndication_primary and sa.added_at = (select min(added_at) from story_article x where x.story_id = sa.story_id)
), placed as (
  select distinct f.story_id, f.article_id, f.kind,
    (select string_agg(distinct ac.relation || '>' || left(sx.slug,30), ', ') from attachment_check ac join story sx on sx.id = ac.story_id
      where ac.article_id = f.article_id and ac.story_id <> f.story_id and sx.created_at < st.created_at
        and ac.created_at <= st.created_at and ac.relation in ('same_event','commentary')) placed_on
  from founders f join st on st.id = f.story_id
)
select st.status, left(st.slug,50) slug, to_char(st.created_at,'MM-DD HH24:MI') at,
  count(*) filter (where p.kind='report') reports,
  count(*) filter (where p.kind='report' and p.placed_on is not null) reports_placed,
  count(*) filter (where p.kind='perspective') persp,
  count(*) filter (where p.kind='perspective' and p.placed_on is not null) persp_placed,
  string_agg(distinct p.placed_on, ' | ') placed_on
from st join placed p on p.story_id = st.id
group by st.id, st.status, st.slug, st.created_at
having count(*) filter (where p.placed_on is not null) > 0
order by st.created_at;
\echo totals
select count(*) stories, count(*) filter (where status='published') published, count(*) filter (where status='candidate') candidates from story where created_at >= '2026-10-01 06:25+00' and kind='event';

-- ==== replay_rule: what a placed-article rule would leave of each founding ====
-- For every event story founded since stage 2: its founding primaries, which of
-- them check B had already placed on another open event story (same_event or
-- commentary, verdict stored before this story was founded), and what is left.
with st as (
  select s.id, s.slug, s.status, s.created_at from story s
  where s.created_at >= '2026-10-01 06:25+00' and s.kind='event'
), f as (
  select sa.story_id, a.id aid, a.kind, o.newsroom_id from story_article sa join st on st.id=sa.story_id
  join article a on a.id=sa.article_id join outlet o on o.id=a.outlet_id
  where a.is_syndication_primary and sa.added_at = (select min(added_at) from story_article x where x.story_id=sa.story_id)
), p as (
  select f.*, exists (
    select 1 from attachment_check ac join story sx on sx.id=ac.story_id join st on st.id=f.story_id
    where ac.article_id=f.aid and ac.story_id<>f.story_id and sx.kind='event' and sx.created_at<st.created_at
      and ac.created_at<=st.created_at and ac.relation in ('same_event','commentary')) placed
  from f
)
select left(st.slug,45) slug, to_char(st.created_at,'MM-DD HH24:MI') at,
  count(distinct newsroom_id) nr_before,
  count(distinct newsroom_id) filter (where not placed) nr_after,
  count(*) filter (where kind='report') rep_before,
  count(*) filter (where kind='report' and not placed) rep_after,
  count(*) filter (where placed) n_placed
from st join p on p.story_id=st.id group by st.id, st.slug, st.created_at
having count(*) filter (where placed) > 0 order by st.created_at;

-- ==== all: every event story founded since stage 2, with its German headline ====
select to_char(s.created_at,'MM-DD HH24:MI') at, left(s.status::text,4) st, s.article_count n, s.newsroom_count nr,
  left(s.slug,48) slug,
  left(coalesce((select y.headline from synthesis y where y.story_id=s.id and y.language='de' order by y.created_at desc limit 1),''),80) headline
from story s where s.created_at >= '2026-10-01 06:25+00' and s.kind='event' order by s.created_at;

-- ==== pairs: pairs of stories whose founders attach to each other ====
-- Pairs of live event stories founded since stage 2 whose founding coverage
-- began within 48 h and whose founding primaries attach to each other by the
-- tracking statistic (mean of the three best cached reranker scores >= 0.20),
-- i.e. commentary.Occurrences' rule for "one occurrence".
with st as (
  select s.id, s.slug, s.status, s.created_at from story s
  where s.created_at >= '2026-10-01 06:25+00' and s.kind='event' and s.status in ('published','candidate')
), f as (
  select sa.story_id, a.id aid, a.published_at from story_article sa join st on st.id=sa.story_id join article a on a.id=sa.article_id
  where a.is_syndication_primary and sa.added_at = (select min(added_at) from story_article x where x.story_id=sa.story_id)
), fs as (select story_id, min(published_at) first_pub from f group by story_id),
pairs as (
  select x.id xid, y.id yid from st x join st y on x.created_at < y.created_at
  join fs fx on fx.story_id=x.id join fs fy on fy.story_id=y.id
  where abs(extract(epoch from fy.first_pub - fx.first_pub)) <= 48*3600
), scored as (
  select p.xid, p.yid, fy.aid, ps.score,
    row_number() over (partition by p.xid, p.yid, fy.aid order by ps.score desc) rk
  from pairs p join f fy on fy.story_id=p.yid join f fx on fx.story_id=p.xid
  join pair_score ps on ((ps.article_a_id=fy.aid and ps.article_b_id=fx.aid) or (ps.article_a_id=fx.aid and ps.article_b_id=fy.aid))
), per_article as (
  select xid, yid, aid, avg(score) s from scored where rk<=3 group by xid, yid, aid
), per_pair as (
  select xid, yid, count(*) filter (where s>=0.20) attaching, (select count(*) from f where f.story_id=yid) n_founders, round(max(s)::numeric,2) best
  from per_article group by xid, yid
)
select left(sx.slug,42) x, to_char(sx.created_at,'MM-DD HH24:MI') x_at, left(sy.slug,42) y, to_char(sy.created_at,'MM-DD HH24:MI') y_at, attaching, n_founders, best
from per_pair pp join story sx on sx.id=pp.xid join story sy on sy.id=pp.yid
where attaching > 0 order by attaching*1.0/n_founders desc, sy.created_at;

-- ==== why: verdicts on the founders of the remaining split stories ====
with y as (select id, slug, created_at from story where created_at >= '2026-10-01 06:25+00' and slug in (
 'le-copilote-du-vol-flydubai-aurait-ete-endoctrine','il-copilota-omanita-del-volo-flydubai-trasferito','schulproteste-in-frankreich',
 'pourquoi-la-colere-des-lyceens-francais-doit-inqui','holen-uns-guetesiegel-der-verfassungsmaessigkeit','gescheiterte-hinrichtung-von-christa-pike-in-den-u','l-onu-demande-de-ne-plus-tenter-d')
 or (created_at >= '2026-10-01 06:25+00' and (slug like 'le-copilote%' or slug like 'il-copilota%' or slug like 'schulproteste%' or slug like 'pourquoi-la-colere%' or slug like 'holen-uns%' or slug like 'gescheiterte-hinrichtung%' or slug like 'l-onu%'))),
f as (select y.slug, y.created_at, a.id aid, a.kind, left(a.title,50) title, o.slug outlet from y join story_article sa on sa.story_id=y.id join article a on a.id=sa.article_id join outlet o on o.id=a.outlet_id
  where a.is_syndication_primary and sa.added_at=(select min(added_at) from story_article x where x.story_id=y.id))
select left(f.slug,24) story, f.kind, f.outlet, f.title,
  coalesce((select string_agg(ac.relation||'>'||left(sx.slug,22)||'@'||to_char(ac.created_at,'DD HH24:MI'), '; ') from attachment_check ac join story sx on sx.id=ac.story_id where ac.article_id=f.aid and ac.story_id<>(select id from story where slug=f.slug)), '-') verdicts
from f order by f.slug, f.kind;

-- ==== race: synthesis rounds before the first release ====
-- A synthesis round = the drafts of one story written in one run (same source_revision).
with st as (select id, slug, status, created_at, published_release_id from story where created_at >= '2026-10-01 06:25+00'),
rounds as (
  select y.story_id, y.source_revision rev, min(y.created_at) at, count(*) n,
    bool_or(exists (select 1 from synthesis_review r where r.synthesis_id=y.id)) reviewed,
    bool_or(y.release_id is not null) released
  from synthesis y join st on st.id=y.story_id group by y.story_id, y.source_revision
), first_rel as (select story_id, min(created_at) at from story_release group by story_id),
per_story as (
  select st.id, st.slug, st.status, st.created_at,
    (select count(*) from rounds r where r.story_id=st.id) rounds_total,
    (select count(*) from rounds r where r.story_id=st.id and not r.reviewed) rounds_unreviewed,
    (select count(*) from rounds r where r.story_id=st.id and (fr.at is null or r.at < fr.at)) rounds_before_first_release,
    (select coalesce(sum(n),0) from rounds r where r.story_id=st.id and (fr.at is null or r.at < fr.at)) drafts_before_first_release,
    extract(epoch from (coalesce(fr.at, now()) - st.created_at))/3600 hours_to_release, fr.at is not null has_release
  from st left join first_rel fr on fr.story_id=st.id
)
select
  count(*) stories,
  count(*) filter (where rounds_total>0) synthesised,
  sum(rounds_total) rounds, sum(rounds_unreviewed) rounds_never_reviewed,
  count(*) filter (where rounds_before_first_release>=2) needed_2plus_rounds,
  count(*) filter (where rounds_before_first_release>=3) needed_3plus_rounds,
  round(avg(hours_to_release) filter (where has_release)::numeric,2) mean_h_to_release,
  round((percentile_cont(0.9) within group (order by hours_to_release) filter (where has_release))::numeric,2) p90_h_to_release,
  count(*) filter (where not has_release and drafts_before_first_release>=6 and hours_to_release>2) candidates_6drafts_2h
from per_story;
\echo per story, two or more rounds before the first release, or none yet
select left(slug,45) slug, status, to_char(created_at,'MM-DD HH24:MI') at, rounds_total, rounds_unreviewed, rounds_before_first_release rb, drafts_before_first_release db, round(hours_to_release::numeric,1) h, has_release
from per_story where rounds_before_first_release>=2 or (not has_release and rounds_total>0) order by rounds_before_first_release desc, created_at;

-- ==== race2: the same, per story ====
-- A synthesis round = the drafts of one story written in one run (same source_revision).
with st as (select id, slug, status, created_at, published_release_id from story where created_at >= '2026-10-01 06:25+00'),
rounds as (
  select y.story_id, y.source_revision rev, min(y.created_at) at, count(*) n,
    bool_or(exists (select 1 from synthesis_review r where r.synthesis_id=y.id)) reviewed,
    bool_or(y.release_id is not null) released
  from synthesis y join st on st.id=y.story_id group by y.story_id, y.source_revision
), first_rel as (select story_id, min(created_at) at from story_release group by story_id),
per_story as (
  select st.id, st.slug, st.status, st.created_at,
    (select count(*) from rounds r where r.story_id=st.id) rounds_total,
    (select count(*) from rounds r where r.story_id=st.id and not r.reviewed) rounds_unreviewed,
    (select count(*) from rounds r where r.story_id=st.id and (fr.at is null or r.at < fr.at)) rounds_before_first_release,
    (select coalesce(sum(n),0) from rounds r where r.story_id=st.id and (fr.at is null or r.at < fr.at)) drafts_before_first_release,
    extract(epoch from (coalesce(fr.at, now()) - st.created_at))/3600 hours_to_release, fr.at is not null has_release
  from st left join first_rel fr on fr.story_id=st.id
)
select left(slug,45) slug, status, to_char(created_at,'MM-DD HH24:MI') at, rounds_total, rounds_unreviewed, rounds_before_first_release rb, drafts_before_first_release db, round(hours_to_release::numeric,1) h, has_release
from per_story where rounds_before_first_release>=2 or (not has_release and rounds_total>0) order by rounds_before_first_release desc, created_at;

-- ==== comm_reports: where reports called commentary ended up ====
-- Reports check B (tracking) called commentary on an event story, since stage 2.
with c as (
  select distinct on (ac.article_id) ac.article_id, ac.story_id, ac.created_at
  from attachment_check ac join article a on a.id=ac.article_id join story s on s.id=ac.story_id
  where a.kind='report' and ac.relation='commentary' and ac.created_at >= '2026-10-01 06:25+00' and s.kind='event'
  order by ac.article_id, ac.created_at
)
select count(*) reports_called_commentary,
  count(*) filter (where exists (select 1 from story_article sa join story s on s.id=sa.story_id where sa.article_id=c.article_id and sa.added_at = (select min(added_at) from story_article x where x.story_id=sa.story_id) and s.created_at >= c.created_at)) founded_a_story_later,
  count(*) filter (where exists (select 1 from story_article sa where sa.article_id=c.article_id)) in_some_story_now,
  count(*) filter (where not exists (select 1 from story_article sa where sa.article_id=c.article_id) and not exists (select 1 from story_commentary sc where sc.article_id=c.article_id)) placed_nowhere
from c;
\echo verdict mix of tracking check B on reports since stage 2
select ac.relation, count(*) from attachment_check ac join article a on a.id=ac.article_id where a.kind='report' and ac.created_at >= '2026-10-01 06:25+00' group by 1 order by 2 desc;

-- ==== cooldown: re-writes of released stories inside the cooldown ====
-- Re-writes of a story that already had a release, and how soon after the
-- previous round they came. resynthesis_cooldown_hours is 6.
with rounds as (
  select y.story_id, y.source_revision rev, min(y.created_at) at
  from synthesis y join story s on s.id=y.story_id
  where s.created_at >= '2026-10-01 06:25+00'
  group by y.story_id, y.source_revision
), seq as (
  select r.*, lag(r.at) over (partition by r.story_id order by r.at) prev_at,
    exists (select 1 from story_release sr where sr.story_id=r.story_id and sr.created_at < r.at) had_release
  from rounds r
)
select count(*) filter (where had_release) rewrites_after_a_release,
  count(*) filter (where had_release and at - prev_at < interval '6 hours') within_6h,
  count(*) filter (where had_release and at - prev_at < interval '90 minutes') within_90min,
  count(distinct story_id) filter (where had_release) stories
from seq;

-- ==== clusters: memberless cluster rows ====
select count(*) clusters, count(*) filter (where not exists (select 1 from cluster_member m where m.cluster_id=c.id)) memberless,
  count(*) filter (where exists (select 1 from story s where s.cluster_id=c.id)) with_story from cluster c;

-- ==== added_links2: links decision 0027 adds: placed reports, slots, and the pairs read ====
-- Links decision 0027 adds: reports tracking's check B called commentary on an
-- event story since stage 2. "now free" = the report is in no story today; the
-- others founded or joined one, which the founding fix of the same branch stops.
with v as (
  select ac.story_id, ac.article_id, ac.created_at, s.status, s.slug,
    exists (select 1 from story_article sa where sa.article_id = ac.article_id) in_story,
    (select count(*) from story_commentary c where c.story_id = ac.story_id) links_now
  from attachment_check ac join article a on a.id = ac.article_id join story s on s.id = ac.story_id
  where a.kind = 'report' and ac.relation = 'commentary' and s.kind = 'event'
    and ac.created_at >= '2026-10-01 06:25+00'
)
select count(*) pairs, count(distinct article_id) reports, count(distinct story_id) stories,
  count(*) filter (where status in ('published','candidate')) on_live_stories,
  count(*) filter (where status in ('published','candidate') and not in_story) on_live_and_free_today,
  count(distinct story_id) filter (where status in ('published','candidate')) live_stories
from v;
\echo per live story: placed reports against the free slots of commentary_per_story (3)
with v as (
  select ac.story_id, ac.article_id, ac.created_at, s.status, s.slug,
    exists (select 1 from story_article sa where sa.article_id = ac.article_id) in_story,
    (select count(*) from story_commentary c where c.story_id = ac.story_id) links_now
  from attachment_check ac join article a on a.id = ac.article_id join story s on s.id = ac.story_id
  where a.kind = 'report' and ac.relation = 'commentary' and s.kind = 'event'
    and ac.created_at >= '2026-10-01 06:25+00'
)
select left(slug,44) story, status, count(*) placed, max(links_now) links_now,
  least(count(*), greatest(3 - max(links_now), 0)) fit_free_slots
from (select * from v where status in ('published','candidate')) x group by slug, status order by placed desc;
\echo read: the pairs
with v as (
  select ac.story_id, ac.article_id, ac.created_at, s.status, s.slug,
    exists (select 1 from story_article sa where sa.article_id = ac.article_id) in_story,
    (select count(*) from story_commentary c where c.story_id = ac.story_id) links_now
  from attachment_check ac join article a on a.id = ac.article_id join story s on s.id = ac.story_id
  where a.kind = 'report' and ac.relation = 'commentary' and s.kind = 'event'
    and ac.created_at >= '2026-10-01 06:25+00'
)
select left(v.slug,34) story, o.slug outlet, left(a.title,70) title, left(ac.reason,90) reason
from v join article a on a.id=v.article_id join outlet o on o.id=a.outlet_id
join attachment_check ac on ac.story_id=v.story_id and ac.article_id=v.article_id
where v.status in ('published','candidate') order by v.created_at;

-- ==== rep_links: existing commentary links by article kind ====
select s.status, (s.created_at >= '2026-10-01 06:25+00') after_cutoff, a.kind, count(*)
from story_commentary c join story s on s.id=c.story_id join article a on a.id=c.article_id
group by 1,2,3 order by 1,2,3;
```
