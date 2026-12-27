"""Independent spot-checks of the aggregate output.

Recounts, from the raw local files with a separate code path, the slice
totals behind the top-3 opponent hotspot claims and the top Cloud9
self-scouting claim, and verifies the published share arithmetic.
Writes output/spot_checks.json. Aggregates only.
"""
import collections
import csv
import json
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from aggregate import load_meta, parse_events
from catalog import EXPECTED_BOUNDS, POSITION_MARGIN_CM
from common import assign_round, parse_ts, stream_jsonl_zst

ROOT = pathlib.Path(__file__).resolve().parent.parent


def recount_slice(target, manifest, games, roster):
    """Recount casts / rounds-with-cast / rounds-present for one slice."""
    rounds_present = 0
    casts = 0
    rounds_with_cast = set()
    radius_rounds = set()
    radius_casts = 0
    aim_earliest = {}  # round -> (cast_t, vx, vy) inside the zone
    centroid = target["top_hotspot"]["centroid"]
    for sid in manifest["series_ids"]:
        wanted = {gid: g for gid, g in games.items()
                  if g["series_id"] == sid and g["map"] == target["map"]
                  and target["team_id"] in (g["team1_id"], g["team2_id"])}
        if not wanted:
            continue
        stats = collections.Counter()
        rnds_by_game, _, _ = parse_events(
            ROOT / "raw" / "events" / f"{sid}.jsonl.zst", wanted, stats)
        for gid, rnds in rnds_by_game.items():
            for rnd in rnds:
                for team_id, side in rnd["sides"].items():
                    side_name = "defense" if side == "defender" else "attack"
                    if (side_name == target["side"]
                            and target["agent"] in rnd["agents"].get(team_id, {})):
                        # team identity checked via roster below for casts;
                        # denominator needs team name match:
                        pass
            # denominator via team name from meta
            g = games[gid]
            for rnd in rnds:
                for team_id, side in rnd["sides"].items():
                    side_name = "defense" if side == "defender" else "attack"
                    if (team_id == target["team_id"] and side_name == target["side"]
                            and target["agent"] in rnd["agents"].get(team_id, {})):
                        rounds_present += 1
        starts = {gid: [r["start_t"] for r in rnds]
                  for gid, rnds in rnds_by_game.items()}
        ab_path = ROOT / "raw" / "ability" / f"{sid}.jsonl.zst"
        if not ab_path.exists():
            continue
        for row in stream_jsonl_zst(ab_path):
            gid = row.get("game_id")
            if gid not in wanted or row.get("ability") != target["ability"]:
                continue
            who = roster.get((gid, row.get("player_id")))
            if not who or who["team_id"] != target["team_id"] or who["agent"] != target["agent"]:
                continue
            if row.get("quality") != "ok":
                continue
            pos = (row.get("interpolated") or {}).get("position") or {}
            if "x" not in pos:
                continue
            b = EXPECTED_BOUNDS[target["map"]]
            if not (b["min"]["x"] - POSITION_MARGIN_CM <= pos["x"] <= b["max"]["x"] + POSITION_MARGIN_CM
                    and b["min"]["y"] - POSITION_MARGIN_CM <= pos["y"] <= b["max"]["y"] + POSITION_MARGIN_CM):
                continue
            cast_t = parse_ts(row.get("occurred_at"))
            rnds = rnds_by_game.get(gid, [])
            idx = assign_round(starts.get(gid, []), cast_t) if cast_t else -1
            if idx < 0 or idx >= len(rnds):
                continue
            rnd = rnds[idx]
            if cast_t > rnd["end_t"] + 15:
                continue
            side = rnd["sides"].get(who["team_id"])
            side_name = "defense" if side == "defender" else "attack"
            if side_name != target["side"]:
                continue
            casts += 1
            rounds_with_cast.add((gid, idx))
            if math.hypot(pos["x"] - centroid["x"], pos["y"] - centroid["y"]) <= target["top_hotspot"].get("radius_cm", 500):
                radius_casts += 1
                radius_rounds.add((gid, idx))
                view = (row.get("interpolated") or {}).get("view") or {}
                if "x" in view and "y" in view:
                    key = (gid, idx)
                    if key not in aim_earliest or cast_t < aim_earliest[key][0]:
                        aim_earliest[key] = (cast_t, view["x"], view["y"])
    aim = target["top_hotspot"].get("aim") or {}
    cos15 = math.cos(math.radians(15))
    aim_within = 0
    for _t, vx, vy in aim_earliest.values():
        norm = math.hypot(vx, vy)
        if norm and (vx / norm) * aim.get("mean_dx", 0) + (vy / norm) * aim.get("mean_dy", 0) >= cos15:
            aim_within += 1
    return {
        "aim_recount_rounds": len(aim_earliest),
        "aim_recount_within_15deg": aim_within,
        "recount_rounds_present": rounds_present,
        "recount_casts": casts,
        "recount_rounds_with_cast": len(rounds_with_cast),
        "radius_recount_casts": radius_casts,
        "radius_recount_rounds": len(radius_rounds),
    }


def main():
    manifest = json.loads((ROOT / "work" / "manifest.json").read_text(encoding="utf-8"))
    insights = json.loads((ROOT / "work" / "insights_candidates.json").read_text(encoding="utf-8"))
    games, roster = load_meta(manifest)
    targets = (insights["top_opponent_defense_hotspots"][:3]
               + insights["cloud9_predictable_defense"][:1])
    checks = []
    for target in targets:
        recount = recount_slice(target, manifest, games, roster)
        published_share = target["top_hotspot"]["share_pct"]
        recomputed = round(100 * target["top_hotspot"]["rounds_covered"]
                           / target["rounds_present"], 1)
        checks.append({
            "claim": {k: target[k] for k in ("map", "team_name", "agent", "ability",
                                             "side", "rounds_present", "casts",
                                             "rounds_with_cast")},
            "top_hotspot": target["top_hotspot"],
            **recount,
            "share_arithmetic_ok": published_share == recomputed,
            "aim_match": (
                recount["aim_recount_rounds"] == (target["top_hotspot"].get("aim") or {}).get("rounds")
                and recount["aim_recount_within_15deg"] == (target["top_hotspot"].get("aim") or {}).get("within_15deg_rounds")),
            "totals_match": (
                recount["recount_rounds_present"] == target["rounds_present"]
                and recount["recount_casts"] == target["casts"]
                and recount["recount_rounds_with_cast"] == target["rounds_with_cast"]),
        })
        print(checks[-1]["claim"], "totals_match", checks[-1]["totals_match"],
              "share_ok", checks[-1]["share_arithmetic_ok"],
              "aim_match", checks[-1]["aim_match"])
    (ROOT / "output" / "spot_checks.json").write_text(
        json.dumps(checks, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
