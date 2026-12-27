"""Select Haven/Lotus series from GRID meta tables -> work/manifest.json.

Reads only meta/games.csv (our own parsing of the provided data tables).
A series is selected when it contains at least one valid Haven or Lotus
game; Cloud9 / Cloud9 GC games on those maps are therefore included.
"""
import csv
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from catalog import MAPS

ROOT = pathlib.Path(__file__).resolve().parent.parent
META = ROOT / "grid-data" / "meta"
OUT = ROOT / "work" / "manifest.json"


def main():
    games = []
    with open(META / "games.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["title"] != "val" or row["session_valid"] != "True":
                continue
            if row["map"] not in MAPS:
                continue
            games.append({
                "series_id": row["series_id"],
                "game_id": row["game_id"],
                "game_number": int(row["game_number"]),
                "map": row["map"],
                "started_at": row["started_at"],
                "team1_id": row["team1_id"], "team1_name": row["team1_name"],
                "team2_id": row["team2_id"], "team2_name": row["team2_name"],
                "score_rounds_proxy": int(row["team1_score"]) + int(row["team2_score"]),
            })
    series_ids = sorted({g["series_id"] for g in games}, key=int)
    manifest = {
        "maps": list(MAPS),
        "series_ids": series_ids,
        "games": games,
        "expected": {
            "series": len(series_ids),
            "games": len(games),
            "games_by_map": {m: sum(1 for g in games if g["map"] == m) for m in MAPS},
            "rounds_proxy_by_map": {
                m: sum(g["score_rounds_proxy"] for g in games if g["map"] == m)
                for m in MAPS
            },
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(json.dumps(manifest["expected"], indent=1))


if __name__ == "__main__":
    main()
