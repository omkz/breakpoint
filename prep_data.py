#!/usr/bin/env python3
"""Regenerate web data from the aggregate output (never from raw GRID data).

Input : ../output/sentinel_profiler.json  (aggregates only, license-safe)
Output: data/meta.json, data/haven.json, data/lotus.json  (minified)

Trimming choices:
- primary-setup slices only (the product claim surface);
- top 4 hotspots per slice, timing summary without histograms;
- short keys, rounded numbers, team display names stripped of the
  meta disambiguation suffix like " (2)" (team_id remains the key).
"""
import json
import re
from pathlib import Path

APP = Path(__file__).resolve().parent
SRC = APP.parent / "output" / "sentinel_profiler.json"
OUT = APP / "data"

DISPLAY = {
    "cypher": "Cypher", "vyse": "Vyse", "killjoy": "Killjoy",
    "chamber": "Chamber", "deadlock": "Deadlock", "sage": "Sage",
    "veto": "Veto",
}
ABILITY = {
    "trapwire": "Trapwire", "razorvine": "Razorvine", "arc-rose": "Arc Rose",
    "shear": "Shear", "alarmbot": "Alarmbot", "turret": "Turret",
    "trademark": "Trademark", "sonic-sensor": "Sonic Sensor",
    "barrier-mesh": "Barrier Mesh", "barrier-orb": "Barrier Orb",
    "chokehold": "Chokehold", "interceptor": "Interceptor",
}

# Site letters, calibrated 2026-12-27 without in-game screenshots:
# each plant-cluster centroid was matched to the nearest official
# "Site" callout coordinate published by valorant-api.com (/v1/maps,
# game-world centimetres, same space as the GRID coordinates).
# Haven: C 2.4 m, A 2.1 m, B 1.7 m. Lotus: A 4.2 m, C 7.1 m, B 5.5 m.
# The next-nearest callout of any other letter is >16 m away on both
# maps, so the assignment is unambiguous. Labels are assigned by
# nearest reference point below, never by list position.
SITE_CALLOUTS = {
    "haven": {"A": (6309, -9226), "B": (1885, -9231), "C": (-2378, -9011)},
    "lotus": {"A": (7736, 5557), "B": (6368, 668), "C": (6677, -4266)},
}


def site_label(map_name: str, x: float, y: float) -> str:
    label, dist = min(
        ((letter, ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5)
         for letter, (cx, cy) in SITE_CALLOUTS[map_name].items()),
        key=lambda t: t[1],
    )
    assert dist < 1000, f"{map_name} site anchor {dist:.0f} cm from {label} callout"
    return label


def display_team(name: str) -> str:
    return re.sub(r"\s*\(\d+\)\s*$", "", name).strip()


def main() -> None:
    data = json.loads(SRC.read_text())
    OUT.mkdir(exist_ok=True)

    meta = {
        "coverage": {
            "series_corpus": 817,          # valid series in the full corpus
            "series_processed": data["meta"]["coverage"]["series_processed"],
            "games": sum(data["meta"]["coverage"]["games_by_map"].values()),
            "rounds": sum(data["meta"]["coverage"]["rounds_by_map"].values()),
            "casts": data["meta"]["coverage"]["casts_aggregated"],
        },
        "hotspot_radius_m": data["meta"]["hotspot_radius_cm"] / 100,
        "definitions": data["meta"]["definitions"],
        "maps": {},
    }
    for name, m in data["maps"].items():
        meta["maps"][name] = {
            "bounds": m["bounds"],
            "games": m["games"],
            "rounds": m["rounds"],
            "sites": [
                {"label": site_label(name, a["centroid"]["x"], a["centroid"]["y"]),
                 "x": a["centroid"]["x"], "y": a["centroid"]["y"],
                 "plants": a["plants"], "share": a["share_pct"]}
                for a in m["site_anchors"]
            ],
        }
    (OUT / "meta.json").write_text(json.dumps(meta, separators=(",", ":")))

    for map_name in ("haven", "lotus"):
        teams = {}
        for t in data["teams"]:
            if t["map"] != map_name:
                continue
            e = teams.setdefault(t["team_id"], {
                "id": t["team_id"], "name": display_team(t["team_name"]),
                "defense": 0, "attack": 0,
            })
            e[t["side"]] = t["rounds"]
        slices = []
        for s in data["slices"]:
            if s["map"] != map_name or not s["primary_setup"] or not s["hotspots"]:
                continue
            tim = s["first_setup_timing"]
            slices.append({
                "team": s["team_id"],
                "agent": DISPLAY.get(s["agent"], s["agent"].title()),
                "ability": ABILITY.get(s["ability"], s["ability"].title()),
                "side": s["side"],
                "n": s["rounds_present"],            # denominator rounds
                "games": s["games_present"],
                "castRounds": s["rounds_with_cast"],
                "castRate": s["cast_round_rate_pct"],
                "replace": s["replacement"]["multi_cast_pct_of_cast_rounds"],
                "medianSetupS": tim["median_s"],
                "readyPct": tim["ready_at_round_start_pct"],
                "hotspots": [
                    {"x": h["centroid"]["x"], "y": h["centroid"]["y"],
                     "rounds": h["rounds_covered"], "share": h["share_pct"],
                     "aim": ({"dx": h["aim"]["mean_dx"], "dy": h["aim"]["mean_dy"],
                              "r": h["aim"]["coherence"],
                              "within": h["aim"]["within_15deg_rounds"],
                              "rounds": h["aim"]["rounds"],
                              "pct": h["aim"]["within_15deg_pct"]}
                             if h.get("aim") else None),
                     "base": ({"rounds": h["league_baseline"]["rounds_covered"],
                               "n": h["league_baseline"]["rounds_present"],
                               "share": h["league_baseline"]["share_pct"],
                               "teams": h["league_baseline"]["teams"]}
                              if h.get("league_baseline") else None)}
                    for h in s["hotspots"][:4]
                ],
            })
        # Background density: every primary-setup hotspot centroid merged
        # onto a 500 cm grid, weighted by rounds covered. Aggregate only;
        # gives the schematic a real setup-geography footprint.
        cells = {}
        for s in slices:
            for h in s["hotspots"]:
                key = (h["x"], h["y"])
                cells[key] = cells.get(key, 0) + h["rounds"]
        density = [{"x": x, "y": y, "w": w} for (x, y), w in cells.items() if w >= 5]
        payload = {
            "teams": sorted(teams.values(), key=lambda t: -(t["defense"] + t["attack"])),
            "slices": slices,
            "density": density,
        }
        (OUT / f"{map_name}.json").write_text(
            json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
        print(map_name, len(payload["teams"]), "teams,", len(slices), "slices")
    print("meta written")


if __name__ == "__main__":
    main()
