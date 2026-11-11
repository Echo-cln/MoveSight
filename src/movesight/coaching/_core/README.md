# Private implementation

This directory retains the tested state machine, projection rules, configuration,
feedback reservations and regression fixtures from the standalone prototype.
Its historic `contracts.reference` types are **private internal records**, not the
team's wire DTOs. Do not import them from A, B or D, serialize them into current
traces, or install them as a replacement for `movesight.contracts`.

The supported entry point is `movesight.coaching.RuleBasedCoachingEngine`. The
public facade validates the untouched team schema 2.0.0 DTOs, translates private
records explicitly in `_boundary.py`, and validates canonical outputs. Versions,
threshold snapshots and profiles are exported by `coaching.registry`.

`demo`, `public_sample` and `__main__` here are historic regression fixtures only.
Use root `run_c.py` or `python -m movesight.coaching` for current schema 2 exports.
