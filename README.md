# Breakpoint

**The setup a coach must break.** Breakpoint profiles where professional
VALORANT teams place their Sentinel setups on Haven and Lotus, with the
sample size behind every claim, the direction the caster faced while
setting up (with its own n/N consistency), a league baseline for the
same zone, a one-page anti-strat card, and a Cloud9 self-scouting
mirror.

Built for the Cloud9 x JetBrains: Sky's The Limit Hackathon 2026
(Category 1, VALORANT tactical scouting) from official GRID match data:
591 series, 726 Haven/Lotus games, 15,011 rounds, 115,341 setup casts.
Aggregates only — no raw match data ships in this repository, and the
map is an original schematic. Site letters are calibrated against
official map callout coordinates.

## Live demo

https://omkz.github.io/breakpoint/ — the full app, every Haven/Lotus
team, no install. Deep links: `?team=SK%20Nebula`, `?mode=self&map=haven`.

## Run it

```bash
cd app
python3 -m http.server 8137
# open http://localhost:8137/
```

## Layout

- `app/` — static web app, no backend, no dependencies.
- `pipeline/` — data pipeline that turns the hackathon GRID corpus into
  the aggregates the app ships. Raw data stays outside this repository.

## Tests

```bash
cd app && node --test tests/logic.test.mjs
cd pipeline && python3 -m pytest tests/ -q
```

Breakpoint is not endorsed by Riot Games or Cloud9.
