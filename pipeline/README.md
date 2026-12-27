# Breakpoint — data pipeline

Builds aggregate hotspot claims from the official GRID starter data for
the Cloud9 x JetBrains hackathon (Category 1, VALORANT scouting).
Concept: per opponent, where their Sentinel setup utility is placed,
how often (n/N rounds), when it is ready, and how often it is re-placed —
plus the same view for Cloud9 / Cloud9 GC self-scouting.

## License discipline

GRID data is licensed for this hackathon only. Raw files (`../raw/`,
`../grid-data/`) and any per-event extracts stay local and must never be
committed or redistributed. Only aggregates (`../output/`) ship in the
demo. Parsing runs sandboxed with declared inputs; no code from the data
repo is ever executed.

## Run

```bash
./run.sh
```

Steps: `select_series.py` (Haven/Lotus series from meta tables) →
`download.py` (resumable fetch of event feeds + ability supplements) →
`aggregate.py` (streaming parse, fixed-radius hotspots, timing, site anchors) →
`validate.py` (independent recount spot-checks) → unit tests.

## Definitions

- Slice = map × team × agent × ability × side (attack/defense).
- Denominator N = rounds where the team fielded that agent on that side.
- Hotspot = fixed 5 m radius circle (greedy, min 3 rounds); share = distinct
  rounds covered / N.
- First setup = first cast of the ability per player-round; timing is
  seconds relative to freeze-time end (negative = ready at round start).
- Only supplement casts with `quality == "ok"` inside map bounds count;
  exclusions are tallied in `output/validation.json`.

## Output

`output/sentinel_profiler.json`: maps (bounds, plant-derived site
anchors), team round coverage, and slices with hotspots, first-setup
timing distribution, and re-placement rates. Every claim carries its
sample size; the app should grey out slices below ~20 rounds present.
