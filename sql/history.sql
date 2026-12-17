-- SCD2 history for one raw table: one row per version of a record.
-- valid_to is the first snapshot the version was missing from or changed in.
-- Rebuilt in full from the raw snapshots, so a rerun gives the same result.
with snapshots as (
  select
    _snapshot_date as snap,
    row_number() over (order by _snapshot_date) as snap_no,
    lead(_snapshot_date) over (order by _snapshot_date) as next_snap
  from (select distinct _snapshot_date from {table}) as d
),
marked as (
  select
    r.*, s.snap_no, s.next_snap,
    case
      when lag(r._row_hash) over w = r._row_hash and lag(s.snap_no) over w = s.snap_no - 1 then 0
      else 1
    end as starts
  from {table} as r
  join snapshots as s on r._snapshot_date = s.snap
  window w as (partition by r._record_key order by s.snap_no)
),
versioned as (
  select
    *,
    sum(starts) over (
      partition by _record_key order by snap_no rows between unbounded preceding and current row
    ) as version_no
  from marked
),
spanned as (
  select
    *,
    last_value(next_snap) over (
      partition by _record_key, version_no order by snap_no
      rows between unbounded preceding and unbounded following
    ) as valid_to
  from versioned
)
select
  * except (snap_no, next_snap, starts, version_no, valid_to),
  _snapshot_date as valid_from,
  valid_to,
  valid_to is null as is_current
from spanned
where starts = 1
