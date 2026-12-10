# Assumptions and decisions

The brief says questions are not answered, so every gap is closed by an explicit assumption here.

## Data model
1. **One timer per loft, `timer_id` equals `loft_id`.** Arrival events carry `timer_id` but no `loft_id`,
   and the race event maps lofts to distances. The simplest consistent reading is that the timer *is* the loft.
2. **Events are stored raw; results are computed on every read.** Late events (a timer that was silent for hours,
   a `clock_check` that arrives after the arrivals, a `ring_replaced` sent days later) change the results
   automatically, with no reprocessing step. A club season is thousands of events, so recomputing is cheap.

## Deduplication
3. Timer events (`arrival`, `power_on`, `clock_check`) are unique by `timer_id + seq`. A repeat is accepted with
   `200 {"status":"duplicate"}` so the sender stops retrying.
4. `race` is unique by `race_id`. The first accepted version wins; a different payload for the same `race_id`
   returns `409`, because silently changing distances after the fact is exactly the kind of dispute the club has.
5. `ring_replaced` is unique by `old_ring + new_ring`.

## Time
6. Order inside a timer is defined by `seq`, never by arrival order over the network.
7. A timer clock is exact until its first `power_on`. Each `power_on` starts a new **clock segment** with an unknown
   offset. A `clock_check` inside that segment gives `offset = true_time - clock`.
8. If a segment has several `clock_check`s, an arrival uses the one with the closest `clock` value
   (handles slow drift better than a single offset).
9. An arrival in a segment without any `clock_check` has **no trustworthy time**. It is left out of the results
   and listed as `pending_clock` in `/races/{id}/diagnostics`. When the check arrives, the bird appears.
   Guessing the time would hand a dispute to the club; waiting for the judge does not.
10. A `clock_check` in the first segment (before any outage) that differs from true time by more than 60 s marks the
    timer as `suspicious` in diagnostics. Results still use the timer clock there, because the brief says clocks are
    accurate until an outage; the flag is for the judges to look at.

## Which arrival counts
11. Only arrivals whose `race_id` matches the race.
12. Only birds listed in `entries`.
13. Only arrivals at the bird's own loft (`timer_id == entry.loft_id`). A bird resting in a neighbour's loft does not finish.
14. Only arrivals strictly after `release_at`. Entries before release are ignored.
15. The **first** valid arrival after release is the finish time; later repeats are ignored.
16. Speed = `distances_m[loft_id] / minutes_since_release`, rounded half-up to 2 decimals.
    Ties are ordered by ring for a stable output.

## Rings
17. Rings never change during a race (brief). A bird whose ring was replaced before the race may still be entered
    under its **old** ring, while the timer reads the **new** one. Arrival rings are resolved through the chain of
    `ring_replaced` events (`new -> old -> older ...`) until a ring from `entries` is found.
18. If the owner never reports the replacement, the arrival ring matches nothing. It is **not** guessed;
    it shows up in diagnostics as `unknown_rings` per loft, so a judge can see "loft 7 has an unknown ring and a
    missing bird".

## Out of scope (time box: 4 hours)
- Season statistics (reliability, lost birds, weather) — the raw events are stored, so these are queries on top,
  not changes to the model. Not built.
- Authentication of senders.
- UI. The API plus `scripts/` are the interface.
