"""Aggregate Sentinel setup casts into hotspot claims for the web app.

Inputs (local only, never committed): raw/events + raw/ability .zst files,
grid-data/meta CSVs, work/manifest.json.
Output: output/sentinel_profiler.json + output/validation.json +
work/insights_candidates.json. Aggregates only - no per-event rows.

Definitions:
- Slice = map x team x agent x ability x side (attack/defense).
- Denominator N = rounds where that team fielded that agent on that side
  on that map (from round-start state in the event feed).
- Hotspot = DBSCAN cluster (eps 700 cm) of cast positions; claim share =
  distinct rounds covered / N.
- First setup = first cast of that ability by the player in the round;
  timing is seconds relative to freeze-time end (negative = placed during
  buy/freeze, ready at round start).
- Quality: only supplement casts with quality == "ok" and a position
  inside map bounds (+1 m margin) are aggregated; exclusions are counted.
- Aim: the caster's view direction at cast time. Per hotspot we report
  the mean facing direction and how many hotspot rounds face within
  15 degrees of it (earliest cast per round), never the placed
  object's own orientation.
- League baseline: for the same zone, rounds other teams cast the same
  ability inside it over rounds those teams fielded the agent on that
  map/side. Separates a team's habit from the map's obvious spot.
"""
import bisect
import collections
import csv
import multiprocessing
import json
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from catalog import (EXPECTED_BOUNDS, HOTSPOT_MIN_ROUNDS,
                     HOTSPOT_RADIUS_CM, MAPS, POSITION_MARGIN_CM, SENTINEL_AGENTS,
                     SENTINEL_SETUP, SITE_EPS_CM, SITE_MIN_POINTS)
from common import (aim_stats, assign_round, dbscan, fixed_radius_hotspots,
                    parse_ts, stream_jsonl_zst, timing_stats)

ROOT = pathlib.Path(__file__).resolve().parent.parent
META = ROOT / "grid-data" / "meta"
EVENT_FILTER = ("game-started-round", "round-ended-freezetime",
                "team-won-round", "player-completed-plantBomb",
                "game-ended-round", "!started-round", "!started-game")


def load_meta(manifest):
    games = {g["game_id"]: g for g in manifest["games"]}
    roster = {}  # (game_id, player_id) -> dict(team_id, team_name, agent, player_name)
    with open(META / "rosters.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["title"] != "val" or row["game_id"] not in games:
                continue
            roster[(row["game_id"], row["player_id"])] = {
                "team_id": row["team_id"], "team_name": row["team_name"],
                "agent": row["character_name"], "player_name": row["player_name"],
            }
    return games, roster


def parse_events(path, wanted_games, stats):
    """Return (rounds_by_game, plant_points_by_map, bounds_by_map).

    rounds_by_game[game_id] = list of round dicts in start order with
    start_t, freeze_end_t, end_t, sides {team_id: side},
    agents {team_id: {agent: player_id}}, winner_team_id.
    """
    rounds = collections.defaultdict(list)
    plants = collections.defaultdict(list)
    bounds = {}
    current = {}  # game_id -> open round dict
    active_gid = None  # game of the most recent round start
    for env in stream_jsonl_zst(path, EVENT_FILTER):
        t = parse_ts(env.get("occurredAt"))
        for ev in env.get("events", []) or []:
            et = ev.get("type") or ""
            if "!" in et:
                stats["rollback_events"] += 1
                continue
            state = ev.get("seriesState") or {}
            # seriesState carries every game in the series; only the game
            # the event belongs to may be read, or rounds duplicate across
            # maps. Round-start/end events name their game as actor; the
            # rest belong to the currently active game.
            actor_id = (ev.get("actor") or {}).get("id")
            if et in ("game-started-round", "game-ended-round"):
                event_gid = actor_id
                if et == "game-started-round":
                    # Track the active game even when it is not a wanted
                    # map, so its rounds are not attributed to the
                    # previous wanted game.
                    active_gid = actor_id
            else:
                event_gid = active_gid
            game_states = [g for g in state.get("games", []) or []
                           if g.get("id") == event_gid]
            if et == "game-started-round":
                for g in game_states:
                    gid = g["id"]
                    if gid not in wanted_games:
                        continue
                    active_gid = gid
                    if rounds[gid] and rounds[gid][-1]["start_t"] == t:
                        stats["duplicate_round_starts"] += 1
                        continue
                    mp = g.get("map") or {}
                    if mp.get("name") in MAPS and mp.get("bounds"):
                        bounds[mp["name"]] = mp["bounds"]
                    sides, agents = {}, {}
                    for team in g.get("teams", []) or []:
                        if team.get("side") in ("attacker", "defender"):
                            sides[team["id"]] = team["side"]
                        agents[team["id"]] = {
                            (pl.get("character") or {}).get("name"): pl["id"]
                            for pl in team.get("players", []) or []
                            if (pl.get("character") or {}).get("name")
                        }
                    if len(sides) != 2:
                        stats["rounds_missing_sides"] += 1
                        continue
                    rnd = {"game_id": gid, "start_t": t, "freeze_end_t": None,
                           "end_t": None, "sides": sides, "agents": agents,
                           "winner_team_id": None}
                    rounds[gid].append(rnd)
                    current[gid] = rnd
            elif et == "round-ended-freezetime":
                rnd = current.get(active_gid)
                if rnd is not None and rnd["freeze_end_t"] is None:
                    rnd["freeze_end_t"] = t
            elif et == "team-won-round":
                rnd = current.get(active_gid)
                if rnd is not None:
                    rnd["winner_team_id"] = actor_id
            elif et == "game-ended-round":
                rnd = current.pop(event_gid, None)
                if rnd is not None:
                    rnd["end_t"] = t
            elif et == "player-completed-plantBomb" and active_gid in wanted_games:
                for g in game_states:
                    map_name = wanted_games[g["id"]]["map"]
                    for team in g.get("teams", []) or []:
                        for pl in team.get("players", []) or []:
                            if pl.get("id") == actor_id and pl.get("position"):
                                pos = pl["position"]
                                plants[map_name].append((pos["x"], pos["y"]))
    for gid, rnds in rounds.items():
        rnds.sort(key=lambda r: r["start_t"])
        for i, rnd in enumerate(rnds):
            if rnd["freeze_end_t"] is None:
                rnd["freeze_end_t"] = rnd["start_t"] + 29
                stats["rounds_missing_freeze_end"] += 1
            if rnd["end_t"] is None:
                rnd["end_t"] = rnds[i + 1]["start_t"] if i + 1 < len(rnds) else rnd["start_t"] + 130
    return rounds, plants, bounds



# --- per-series worker (parallel, cached) ---------------------------------
# Cache files under work/series_cache/ hold per-series parsed rounds and
# cast points. They are derived extracts: local only, never committed or
# shipped. Only output/ aggregates leave this machine.
_GAMES = {}
_ROSTER = {}


def _init_worker(games, roster):
    global _GAMES, _ROSTER
    _GAMES, _ROSTER = games, roster


def process_series(sid):
    stats = collections.Counter()
    quality_counts = collections.Counter()
    unknown = collections.Counter()
    wanted = {gid: g for gid, g in _GAMES.items() if g["series_id"] == sid}
    ev_path = ROOT / "raw" / "events" / f"{sid}.jsonl.zst"
    ab_path = ROOT / "raw" / "ability" / f"{sid}.jsonl.zst"
    if not ev_path.exists() or not ab_path.exists():
        return {"series_id": sid, "missing": True}
    rounds_by_game, plants, bounds = parse_events(ev_path, wanted, stats)
    round_starts = {gid: [r["start_t"] for r in rnds]
                    for gid, rnds in rounds_by_game.items()}
    slice_points = collections.defaultdict(list)
    for row in stream_jsonl_zst(ab_path):
        gid = row.get("game_id")
        if gid not in _GAMES:
            continue
        stats["casts_in_scope_games"] += 1
        who = _ROSTER.get((gid, row.get("player_id")))
        if who is None:
            stats["casts_unknown_player"] += 1
            continue
        agent = who["agent"]
        if agent not in SENTINEL_AGENTS:
            continue
        stats["sentinel_casts"] += 1
        ability = row.get("ability")
        if ability not in SENTINEL_SETUP[agent]:
            unknown[f"{agent}:{ability}"] += 1
            continue
        stats["setup_casts"] += 1
        quality_counts[row.get("quality")] += 1
        if row.get("quality") != "ok":
            stats["excluded_quality"] += 1
            continue
        pos = (row.get("interpolated") or {}).get("position") or {}
        if "x" not in pos or "y" not in pos:
            stats["excluded_no_position"] += 1
            continue
        map_name = _GAMES[gid]["map"]
        b = EXPECTED_BOUNDS[map_name]
        if not (b["min"]["x"] - POSITION_MARGIN_CM <= pos["x"] <= b["max"]["x"] + POSITION_MARGIN_CM
                and b["min"]["y"] - POSITION_MARGIN_CM <= pos["y"] <= b["max"]["y"] + POSITION_MARGIN_CM):
            stats["excluded_out_of_bounds"] += 1
            continue
        view = (row.get("interpolated") or {}).get("view") or {}
        cast_t = parse_ts(row.get("occurred_at"))
        rnds = rounds_by_game.get(gid, [])
        idx = assign_round(round_starts.get(gid, []), cast_t) if cast_t else -1
        if idx < 0 or idx >= len(rnds):
            stats["excluded_no_round"] += 1
            continue
        rnd = rnds[idx]
        if cast_t > rnd["end_t"] + 15:
            stats["excluded_after_round_end"] += 1
            continue
        side = rnd["sides"].get(who["team_id"])
        if side is None:
            stats["excluded_no_side"] += 1
            continue
        key = "|".join([map_name, who["team_id"], agent, ability, side])
        slice_points[key].append([pos["x"], pos["y"], gid, idx,
                                  cast_t - rnd["freeze_end_t"], row["player_id"],
                                  view.get("x"), view.get("y")])
        stats["casts_aggregated"] += 1
    return {
        "cache_version": 2,
        "series_id": sid,
        "raw_sizes": [ev_path.stat().st_size, ab_path.stat().st_size],
        "rounds_by_game": rounds_by_game,
        "plants": {m: [list(p) for p in pts] for m, pts in plants.items()},
        "bounds": bounds,
        "slice_points": dict(slice_points),
        "stats": dict(stats),
        "quality_counts": dict(quality_counts),
        "unknown_abilities": dict(unknown),
    }


def main():
    manifest = json.loads((ROOT / "work" / "manifest.json").read_text(encoding="utf-8"))
    games, roster = load_meta(manifest)
    cache_dir = ROOT / "work" / "series_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    results, todo = [], []
    for sid in manifest["series_ids"]:
        cache_file = cache_dir / f"{sid}.json"
        ev_path = ROOT / "raw" / "events" / f"{sid}.jsonl.zst"
        ab_path = ROOT / "raw" / "ability" / f"{sid}.jsonl.zst"
        if cache_file.exists() and ev_path.exists() and ab_path.exists():
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if (cached.get("cache_version") == 2
                    and cached.get("raw_sizes") == [ev_path.stat().st_size, ab_path.stat().st_size]):
                results.append(cached)
                continue
        todo.append(sid)
    print(f"series cached {len(results)}, to process {len(todo)}", flush=True)
    if todo:
        with multiprocessing.Pool(4, initializer=_init_worker,
                                  initargs=(games, roster)) as pool:
            for i, result in enumerate(pool.imap_unordered(process_series, todo), 1):
                if not result.get("missing"):
                    (cache_dir / f"{result['series_id']}.json").write_text(
                        json.dumps(result), encoding="utf-8")
                results.append(result)
                if i % 100 == 0:
                    print(f"processed {i}/{len(todo)}", flush=True)

    stats = collections.Counter()
    quality_counts = collections.Counter()
    unknown_abilities = collections.Counter()
    rounds_by_game = {}
    plants = collections.defaultdict(list)
    bounds_seen = {}
    slice_points = collections.defaultdict(list)
    missing_files = []
    series_processed = 0
    for result in results:
        if result.get("missing"):
            missing_files.append(result["series_id"])
            continue
        series_processed += 1
        rounds_by_game.update(result["rounds_by_game"])
        for m, pts in result["plants"].items():
            plants[m].extend(tuple(p) for p in pts)
        bounds_seen.update(result["bounds"])
        for key, pts in result["slice_points"].items():
            map_name, team_id, agent, ability, side = key.split("|")
            for x, y, gid, idx, sec_rel, player_id, vx, vy in pts:
                slice_points[(map_name, team_id, agent, ability, side)].append(
                    (x, y, (gid, idx), sec_rel, player_id, vx, vy))
        stats.update(result["stats"])
        quality_counts.update(result["quality_counts"])
        unknown_abilities.update(result["unknown_abilities"])

    # Denominators + team coverage from parsed rounds.
    denom = collections.Counter()
    denom_games = collections.defaultdict(set)
    team_rounds = collections.Counter()
    team_wins = collections.Counter()
    team_names = {}
    parsed_rounds_by_map = collections.Counter()
    parsed_games_by_map = collections.Counter()
    for gid, rnds in rounds_by_game.items():
        g = games[gid]
        parsed_games_by_map[g["map"]] += 1
        for rnd in rnds:
            parsed_rounds_by_map[g["map"]] += 1
            for team_id, side in rnd["sides"].items():
                team_rounds[(g["map"], team_id, side)] += 1
                if rnd["winner_team_id"] == team_id:
                    team_wins[(g["map"], team_id, side)] += 1
                for agent in rnd["agents"].get(team_id, {}):
                    if agent in SENTINEL_AGENTS:
                        key = (g["map"], team_id, agent, side)
                        denom[key] += 1
                        denom_games[key].add(gid)
    for g in games.values():
        team_names[g["team1_id"]] = g["team1_name"]
        team_names[g["team2_id"]] = g["team2_name"]

    # League-baseline index: every cast point grouped by
    # map/agent/ability/side on a hotspot-radius grid, so a zone query
    # only touches nearby points.
    baseline_groups = {}
    for (map_name, team_id, agent, ability, side), points in slice_points.items():
        group = baseline_groups.setdefault((map_name, agent, ability, side),
                                           {"points": [], "grid": collections.defaultdict(list)})
        for x, y, round_key, _sec, _pid, _vx, _vy in points:
            i = len(group["points"])
            group["points"].append((x, y, round_key, team_id))
            group["grid"][(int(x // HOTSPOT_RADIUS_CM),
                           int(y // HOTSPOT_RADIUS_CM))].append(i)

    denom_totals = collections.Counter()
    for (m, _t, a, sd), n in denom.items():
        denom_totals[(m, a, sd)] += n

    def league_baseline(map_name, agent, ability, side, team_id, cx, cy):
        group = baseline_groups.get((map_name, agent, ability, side))
        other_rounds = (denom_totals[(map_name, agent, side)]
                        - denom.get((map_name, team_id, agent, side), 0))
        if group is None or not other_rounds:
            return None
        gx, gy = int(cx // HOTSPOT_RADIUS_CM), int(cy // HOTSPOT_RADIUS_CM)
        covered = set()
        teams = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i in group["grid"].get((gx + dx, gy + dy), ()):
                    x, y, round_key, t = group["points"][i]
                    if t == team_id:
                        continue
                    if math.hypot(x - cx, y - cy) <= HOTSPOT_RADIUS_CM:
                        covered.add(round_key)
                        teams.add(t)
        return {
            "rounds_covered": len(covered),
            "rounds_present": other_rounds,
            "share_pct": round(100 * len(covered) / other_rounds, 1),
            "teams": len(teams),
        }

    # Build slices with hotspots.
    slices = []
    for key in sorted(slice_points):
        map_name, team_id, agent, ability, side = key
        points = slice_points[key]
        n_rounds = denom.get((map_name, team_id, agent, side), 0)
        # first cast per player-round + re-placement
        by_player_round = collections.defaultdict(list)
        for p in points:
            by_player_round[(p[4], p[2])].append(p[3])
        first_secs, second_secs, multi = [], [], 0
        for secs in by_player_round.values():
            secs.sort()
            first_secs.append(secs[0])
            if len(secs) >= 2:
                multi += 1
                second_secs.append(secs[1])
        rounds_with_cast = len({p[2] for p in points})
        found = fixed_radius_hotspots(points, HOTSPOT_RADIUS_CM,
                                      max_hotspots=6,
                                      min_rounds=HOTSPOT_MIN_ROUNDS)
        hotspots = []
        clustered = 0
        for cx, cy, cl in found:
            clustered += len(cl)
            covered = len({points[i][2] for i in cl})
            earliest = {}
            for i in cl:
                p = points[i]
                if p[5] is None or p[6] is None:
                    continue
                if p[2] not in earliest or p[3] < earliest[p[2]][0]:
                    earliest[p[2]] = (p[3], p[5], p[6])
            hotspots.append({
                "centroid": {"x": round(cx), "y": round(cy)},
                "radius_cm": HOTSPOT_RADIUS_CM,
                "casts": len(cl),
                "rounds_covered": covered,
                "share_pct": round(100 * covered / n_rounds, 1) if n_rounds else None,
                "aim": aim_stats([(vx, vy) for _sec, vx, vy in earliest.values()]),
                "league_baseline": league_baseline(
                    map_name, agent, ability, side, team_id, cx, cy),
            })
        slices.append({
            "map": map_name,
            "team_id": team_id,
            "team_name": team_names.get(team_id, team_id),
            "is_cloud9": team_names.get(team_id) in ("Cloud9", "Cloud9 GC"),
            "agent": agent,
            "ability": ability,
            "primary_setup": SENTINEL_SETUP[agent][ability],
            "side": "defense" if side == "defender" else "attack",
            "rounds_present": n_rounds,
            "games_present": len(denom_games.get((map_name, team_id, agent, side), ())),
            "casts": len(points),
            "rounds_with_cast": rounds_with_cast,
            "cast_round_rate_pct": round(100 * rounds_with_cast / n_rounds, 1) if n_rounds else None,
            "casts_per_round_present": round(len(points) / n_rounds, 2) if n_rounds else None,
            "replacement": {
                "multi_cast_rounds": multi,
                "multi_cast_pct_of_cast_rounds": round(100 * multi / rounds_with_cast, 1) if rounds_with_cast else None,
                "median_second_cast_s": round(sorted(second_secs)[len(second_secs) // 2], 1) if second_secs else None,
            },
            "first_setup_timing": timing_stats(first_secs),
            "hotspots": hotspots[:6],
            "noise_casts": len(points) - clustered,
        })

    # Site anchors from bomb-plant positions.
    maps_out = {}
    for map_name in MAPS:
        pts = plants.get(map_name, [])
        clusters = dbscan(pts, SITE_EPS_CM, SITE_MIN_POINTS)
        anchors = []
        for cl in clusters:
            xs = [pts[i][0] for i in cl]
            ys = [pts[i][1] for i in cl]
            anchors.append({
                "centroid": {"x": round(sum(xs) / len(xs)), "y": round(sum(ys) / len(ys))},
                "plants": len(cl),
                "share_pct": round(100 * len(cl) / len(pts), 1) if pts else None,
            })
        anchors.sort(key=lambda a: -a["plants"])
        maps_out[map_name] = {
            "bounds": EXPECTED_BOUNDS[map_name],
            "bounds_from_feed": bounds_seen.get(map_name),
            "games": parsed_games_by_map[map_name],
            "rounds": parsed_rounds_by_map[map_name],
            "plant_positions": len(pts),
            "site_anchors": anchors[:5],
        }

    teams_out = []
    for (map_name, team_id, side), n in sorted(team_rounds.items()):
        teams_out.append({
            "map": map_name, "team_id": team_id,
            "team_name": team_names.get(team_id, team_id),
            "side": "defense" if side == "defender" else "attack",
            "rounds": n, "round_wins": team_wins[(map_name, team_id, side)],
            "round_win_pct": round(100 * team_wins[(map_name, team_id, side)] / n, 1),
        })

    output = {
        "meta": {
            "product": "Breakpoint aggregates",
            "maps": list(MAPS),
            "hotspot_radius_cm": HOTSPOT_RADIUS_CM,
            "definitions": {
                "rounds_present": "rounds where the team fielded that agent on that side/map",
                "hotspot_share_pct": "distinct rounds with a cast in the cluster / rounds_present",
                "first_setup_timing": "seconds of first cast of the ability per player-round, relative to freeze-time end; negative = ready at round start",
                "quality": "only supplement casts with quality=ok inside map bounds are aggregated",
                "aim": "caster view direction at cast time; within_15deg_rounds counts hotspot rounds facing within 15 degrees of the mean direction (earliest cast per round)",
                "league_baseline": "other teams' rounds with a cast of the same ability inside the same zone, over rounds those teams fielded the agent on that map/side",
            },
            "coverage": {
                "series_processed": series_processed,
                "series_selected": len(manifest["series_ids"]),
                "games_by_map": dict(parsed_games_by_map),
                "rounds_by_map": dict(parsed_rounds_by_map),
                "casts_aggregated": stats["casts_aggregated"],
            },
        },
        "maps": maps_out,
        "teams": teams_out,
        "slices": slices,
    }
    out_dir = ROOT / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "sentinel_profiler.json").write_text(
        json.dumps(output, indent=1), encoding="utf-8")

    validation = {
        "expected_from_meta": manifest["expected"],
        "parsed_games_by_map": dict(parsed_games_by_map),
        "parsed_rounds_by_map": dict(parsed_rounds_by_map),
        "series_processed": series_processed,
        "missing_series_files": missing_files,
        "stats": dict(stats),
        "quality_counts_setup_casts": dict(quality_counts),
        "unknown_sentinel_abilities": unknown_abilities.most_common(30),
        "bounds_from_feed": bounds_seen,
        "slices": len(slices),
    }
    (out_dir / "validation.json").write_text(
        json.dumps(validation, indent=1), encoding="utf-8")

    # Insight candidates for the report / anti-strat card.
    def claim(s):
        h = s["hotspots"][0] if s["hotspots"] else None
        return {**{k: s[k] for k in ("map", "team_id", "team_name", "agent", "ability", "side",
                                     "rounds_present", "games_present", "casts",
                                     "rounds_with_cast", "cast_round_rate_pct")},
                "top_hotspot": h,
                "first_setup_timing": s["first_setup_timing"],
                "replacement": s["replacement"]}

    opp = [s for s in slices if not s["is_cloud9"] and s["side"] == "defense"
           and s["primary_setup"] and s["rounds_present"] >= 30 and s["hotspots"]]
    opp.sort(key=lambda s: -s["hotspots"][0]["share_pct"])
    c9 = [s for s in slices if s["is_cloud9"] and s["side"] == "defense"
          and s["primary_setup"] and s["rounds_present"] >= 10 and s["hotspots"]]
    c9.sort(key=lambda s: -s["hotspots"][0]["share_pct"])
    late = [s for s in slices if s["side"] == "defense" and s["primary_setup"]
            and s["rounds_present"] >= 30 and s["first_setup_timing"]]
    late.sort(key=lambda s: -s["first_setup_timing"]["median_s"])
    insights = {
        "top_opponent_defense_hotspots": [claim(s) for s in opp[:15]],
        "cloud9_predictable_defense": [claim(s) for s in c9[:15]],
        "latest_first_setups": [claim(s) for s in late[:10]],
    }
    (ROOT / "work" / "insights_candidates.json").write_text(
        json.dumps(insights, indent=1), encoding="utf-8")
    print(json.dumps({"coverage": output["meta"]["coverage"],
                      "slices": len(slices),
                      "stats": dict(stats)}, indent=1))


if __name__ == "__main__":
    main()
