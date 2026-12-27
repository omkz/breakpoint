# Breakpoint

VALORANT Sentinel setup scouting for the Cloud9 × JetBrains hackathon,
Category 1 (VAL/GC). Pick an opponent, map, and side; see their most
predictable Sentinel setup zones with the sample size behind every claim,
the direction the caster faced while setting up (with its own n/N
consistency), a league baseline for the same zone, a one-page
anti-strat card, and a Cloud9 self-scouting mirror.

Static site, no backend, no dependencies. Aggregate statistics only —
no raw GRID match data ships with this app, and the map is an original
schematic drawn from data bounds, plant-cluster site anchors, and setup
density. No game artwork.

## Run it

```bash
cd app
python3 -m http.server 8137
# open http://localhost:8137/
```

Deep links for demos: `?team=SK%20Nebula`, `?team=Cloud9`,
`?mode=self&map=haven`, `?map=haven&side=attack`.

## Regenerate web data

```bash
python3 prep_data.py   # reads ../output/sentinel_profiler.json (aggregates)
node --test tests/logic.test.mjs
```

Payload: `data/meta.json` ~1 KB, `data/haven.json` ~431 KB
(~70 KB gzip), `data/lotus.json` ~586 KB (~92 KB gzip), loaded per map.

## Working in WebStorm (genuine JetBrains workflow)

1. Open this `app/` folder as the project in WebStorm (trial already
   activated). Let WebStorm index it; the `.idea/` folder it creates is
   real evidence — commit it as-is, never hand-write it.
2. Run configuration: add a JavaScript Debug / built-in web server run
   config pointing at `index.html`, or run `python3 -m http.server 8137`
   from WebStorm's terminal and open the URL in the IDE browser preview.
3. Use Air inside WebStorm for agent tasks (Junie/Codex/Claude): e.g.
   "add a print stylesheet for the anti-strat card", review the diff in
   the IDE, run `node --test tests/logic.test.mjs` from the IDE test
   runner before accepting.
4. Use DataGrip or PyCharm to inspect `../output/sentinel_profiler.json`
   aggregates when checking a claim by hand.
5. Keep notes of what each tool actually did in `AI_SHOWCASE.md` as the
   work happens (bonus-prize story), with screenshots from the IDE.
