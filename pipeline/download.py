"""Download selected series files from the public GRID starter repo.

Resumable/idempotent: existing non-trivial files are skipped, downloads go
to a .part file and are renamed on success, failures are retried with
backoff and reported. Raw files stay under raw/ (local only, never
committed). This step only fetches files; it does not parse data content.
"""
import concurrent.futures
import json
import pathlib
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "work" / "manifest.json"
BASE = "https://raw.githubusercontent.com/cloud9esports/stl-hackathon-2026-grid-starter/main"
WORKERS = 6


def fetch(job):
    url, dest = job
    if dest.exists() and dest.stat().st_size > 10_000:
        return (str(dest), "skipped")
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    last_err = None
    for attempt in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "sentinel-profiler-pipeline"})
            with urllib.request.urlopen(req, timeout=60) as resp, open(part, "wb") as out:
                while True:
                    chunk = resp.read(1 << 16)
                    if not chunk:
                        break
                    out.write(chunk)
            if part.stat().st_size <= 10_000:
                raise IOError(f"suspiciously small download: {part.stat().st_size} bytes")
            part.rename(dest)
            return (str(dest), "downloaded")
        except Exception as exc:  # noqa: BLE001 - reported, retried
            last_err = str(exc)
            time.sleep(2 ** attempt)
    return (str(dest), f"FAILED: {last_err}")


def main():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    jobs = []
    for sid in manifest["series_ids"]:
        jobs.append((f"{BASE}/val-ability-supplements/{sid}.jsonl.zst",
                     ROOT / "raw" / "ability" / f"{sid}.jsonl.zst"))
        jobs.append((f"{BASE}/val/events_{sid}_grid.jsonl.zst",
                     ROOT / "raw" / "events" / f"{sid}.jsonl.zst"))
    counts = {"downloaded": 0, "skipped": 0, "failed": 0}
    failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for i, (dest, status) in enumerate(pool.map(fetch, jobs), 1):
            if status.startswith("FAILED"):
                counts["failed"] += 1
                failures.append({"file": dest, "error": status})
            else:
                counts[status] += 1
            if i % 100 == 0:
                print(f"{i}/{len(jobs)} {counts}", flush=True)
    print(json.dumps(counts, indent=1))
    (ROOT / "work" / "download_failures.json").write_text(
        json.dumps(failures, indent=1), encoding="utf-8")
    if failures:
        print(f"{len(failures)} failures; rerun to resume")


if __name__ == "__main__":
    main()
