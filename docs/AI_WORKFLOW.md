# How AI agents were used

The whole repository was produced with an AI coding agent (Claude) under my direction and review.
The commit history is kept as is, so the order of work is visible.

## Order of work (see `git log`)
1. **Assumptions first.** The agent turned the brief into `docs/ASSUMPTIONS.md` and `AGENTS.md` before any code,
   because the brief deliberately answers no questions. I reviewed each assumption (e.g. "timer_id = loft_id",
   "no clock check means the bird waits, not guessed").
2. **Failure scenario as tests, red.** `tests/scenarios.py` is a hand-checkable race with every hazard from the
   brief; expected speeds are computed in comments so a human can verify them without running anything.
3. **Pure engine until green.** `app/results.py` was written against those tests. Shuffling and duplicating the
   scenario with 20 seeds is part of the suite.
4. **Wiring.** API and PostgreSQL storage, then an HTTP replay of the same scenario (`scripts/replay.py`).
5. **Simulator with ground truth.** Instead of only generating noise, the simulator knows the true times and checks
   the app after every race. That turns the running system into a continuous test.
6. **Review pass.** A separate pass re-read the brief line by line against the code and docs.

## What the agent got wrong and how it was caught
- The first HTTP replay reused loft/timer ids between runs. Because clock segments are per timer, a power outage from
  an earlier run would have shifted the next run's segment. Caught while reviewing the replay design; fixed by giving
  each replay its own lofts/timers.
- Simulator expected speeds used Python's banker's `round()` while the app rounds half-up; caught by reading the two
  side by side, unified to `Decimal` half-up.

## Guard rails for agents
`AGENTS.md`: rules live only in the pure module, every rule change starts with a failing test, never edit expected
numbers without writing why, the two brief endpoints are frozen.
