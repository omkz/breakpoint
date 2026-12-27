"""Shared helpers: streaming .zst JSONL, timestamps, clustering, timing stats.

Pure standard library. Decompression streams through the system `zstdcat`
so no file is ever fully decompressed to disk.
"""
import bisect
import collections
import datetime
import json
import math
import subprocess


def stream_jsonl_zst(path, line_filter=None):
    """Yield parsed JSON objects from a .jsonl.zst file, streaming.

    line_filter: optional tuple of substrings; lines containing none of them
    are skipped before JSON parsing (event feeds are mostly state snapshots
    we do not need).
    """
    # Event feeds decompress to tens of GB of state snapshots; pre-filter
    # with grep (C-speed) before Python sees a line.
    zstd = subprocess.Popen(["zstdcat", str(path)], stdout=subprocess.PIPE)
    if line_filter:
        pattern = "|".join(line_filter)
        proc = subprocess.Popen(
            ["grep", "-a", "-E", pattern],
            stdin=zstd.stdout, stdout=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
        )
        zstd.stdout.close()
    else:
        proc = subprocess.Popen(
            ["cat"], stdin=zstd.stdout, stdout=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
        )
        zstd.stdout.close()
    try:
        for line in proc.stdout:
            if line.strip():
                yield json.loads(line)
    finally:
        proc.stdout.close()
        proc.wait()
        zstd.wait()


def parse_ts(s):
    if not s:
        return None
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def percentile(sorted_vals, p):
    if not sorted_vals:
        return None
    idx = min(len(sorted_vals) - 1, max(0, int(p * len(sorted_vals))))
    return sorted_vals[idx]


def timing_stats(seconds):
    """Distribution of seconds relative to freeze-time end (negative = the
    setup was already placed during buy/freeze, ready at round start)."""
    if not seconds:
        return None
    vals = sorted(seconds)
    bins = [(-999, -15), (-15, 0), (0, 15), (15, 30), (30, 60), (60, 999)]
    hist = []
    for lo, hi in bins:
        n = sum(1 for v in vals if lo <= v < hi)
        hist.append({"lo_s": lo if lo > -999 else None,
                     "hi_s": hi if hi < 999 else None,
                     "n": n, "pct": round(100 * n / len(vals), 1)})
    return {
        "n": len(vals),
        "median_s": round(percentile(vals, 0.5), 1),
        "p25_s": round(percentile(vals, 0.25), 1),
        "p75_s": round(percentile(vals, 0.75), 1),
        "ready_at_round_start_pct": round(100 * sum(1 for v in vals if v <= 0) / len(vals), 1),
        "within_15s_pct": round(100 * sum(1 for v in vals if v <= 15) / len(vals), 1),
        "histogram": hist,
    }


def dbscan(points, eps, min_points):
    """Deterministic DBSCAN over (x, y, ...) tuples; returns list of index
    lists (clusters only, noise excluded). Grid-accelerated neighbour search.
    Points are processed in input order, so output is stable across runs.
    """
    n = len(points)
    if n == 0:
        return []
    cell = eps
    grid = collections.defaultdict(list)
    for i, p in enumerate(points):
        grid[(int(p[0] // cell), int(p[1] // cell))].append(i)

    def neighbours(i):
        x, y = points[i][0], points[i][1]
        cx, cy = int(x // cell), int(y // cell)
        out = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((cx + dx, cy + dy), ()):
                    if math.hypot(points[j][0] - x, points[j][1] - y) <= eps:
                        out.append(j)
        return out

    labels = [None] * n  # None=unvisited, -1=noise, >=0 cluster id
    clusters = []
    for i in range(n):
        if labels[i] is not None:
            continue
        if len(neighbours(i)) < min_points:
            labels[i] = -1
            continue
        cid = len(clusters)
        cluster = []
        queue = collections.deque([i])
        labels[i] = cid
        while queue:
            j = queue.popleft()
            cluster.append(j)
            jn = neighbours(j)
            if len(jn) < min_points:
                continue  # border point: in cluster, does not expand
            for k in jn:
                if labels[k] is None or labels[k] == -1:
                    labels[k] = cid
                    queue.append(k)
        clusters.append(sorted(cluster))
    return clusters


def aim_stats(vectors):
    """Facing-direction consistency for one hotspot.

    vectors: one (vx, vy) view direction per round (the earliest cast in
    the zone that round). Returns the mean direction as a unit vector,
    the mean resultant length R (1 = identical facing every round), and
    how many rounds face within 15 degrees of that mean direction, so
    the claim can carry its own n/N like every other claim here.
    """
    units = []
    for vx, vy in vectors:
        norm = math.hypot(vx, vy)
        if norm > 0:
            units.append((vx / norm, vy / norm))
    if not units:
        return None
    mx = sum(u[0] for u in units) / len(units)
    my = sum(u[1] for u in units) / len(units)
    coherence = math.hypot(mx, my)
    if coherence == 0:
        return None
    dx, dy = mx / coherence, my / coherence
    cos15 = math.cos(math.radians(15))
    within = sum(1 for ux, uy in units if ux * dx + uy * dy >= cos15)
    return {
        "rounds": len(units),
        "mean_dx": round(dx, 4),
        "mean_dy": round(dy, 4),
        "coherence": round(coherence, 3),
        "within_15deg_rounds": within,
        "within_15deg_pct": round(100 * within / len(units), 1),
    }


def assign_round(round_starts, t):
    """Index of the round containing time t, or -1 if before the first."""
    return bisect.bisect_right(round_starts, t) - 1


def fixed_radius_hotspots(points, radius, max_hotspots=6, min_rounds=3):
    """Greedy fixed-radius hotspot extraction.

    points: tuples (x, y, round_key, ...). Returns list of
    (center_x, center_y, [point indices]) where every returned hotspot is
    exactly the set of remaining points within `radius` of its center, so
    a claim "within R of this point in n/N rounds" recounts exactly.
    Candidate centers sit on a radius/2 grid; after a hotspot is taken its
    points are removed before the next is chosen. Deterministic.
    """
    remaining = list(range(len(points)))
    hotspots = []
    step = radius / 2
    while remaining and len(hotspots) < max_hotspots:
        candidates = {(round(points[i][0] / step) * step,
                       round(points[i][1] / step) * step) for i in remaining}
        best = None  # (rounds_covered, casts, center, indices)
        for cx, cy in sorted(candidates):
            idx = [i for i in remaining
                   if math.hypot(points[i][0] - cx, points[i][1] - cy) <= radius]
            if not idx:
                continue
            covered = len({points[i][2] for i in idx})
            score = (covered, len(idx))
            if best is None or score > best[0]:
                best = (score, (cx, cy), idx)
        if best is None or best[0][0] < min_rounds:
            break
        _, (cx, cy), idx = best
        hotspots.append((cx, cy, idx))
        taken = set(idx)
        remaining = [i for i in remaining if i not in taken]
    return hotspots
