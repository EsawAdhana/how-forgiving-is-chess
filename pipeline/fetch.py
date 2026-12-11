"""Download the first ~1.15 GB (about one full day) of several Lichess monthly dumps.

The server caps each connection at ~0.4 MB/s and answers 429 past ~4 connections,
so this splits each file into byte ranges and runs at most 4 at a time. Resumable:
each part appends from where it stopped. The .zst stream is a single frame, so only
the start of a file can be decoded; that is why we take day 1 of each month.

Usage: python3 -I fetch.py <raw_dir> <month> [<month> ...]     e.g. 2026-08 2026-09
"""
import os, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

END = 1_150_000_000
PARTS = 8
WORKERS = 4
URL = "https://database.lichess.org/standard/lichess_db_standard_rated_{}.pgn.zst"


def plan(raw, month):
    """Part 00 is whatever an earlier single-stream run left; the rest split evenly."""
    p0 = os.path.join(raw, f"games_{month}.part00")
    have = os.path.getsize(p0) if os.path.exists(p0) else 0
    jobs = [(p0, 0, have - 1)] if have else []
    step = (END - have) // PARTS + 1
    for i in range(1, PARTS + 1):
        s, e = have + (i - 1) * step, min(END, have + i * step - 1)
        jobs.append((os.path.join(raw, f"games_{month}.part{i:02d}"), s, e))
    return jobs


def fetch(job, url):
    path, s, e = job
    want = e - s + 1
    for attempt in range(60):
        got = os.path.getsize(path) if os.path.exists(path) else 0
        if got >= want:
            return path, got
        req = urllib.request.Request(url, headers={"Range": f"bytes={s + got}-{e}",
                                                   "User-Agent": "cs448b-class-project"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r, open(path, "ab") as f:
                if r.status != 206:
                    raise RuntimeError(f"expected 206, got {r.status}")
                while chunk := r.read(1 << 20):
                    f.write(chunk)
        except urllib.error.HTTPError as err:
            if err.code != 429:
                raise
            time.sleep(5 + attempt)  # too many connections; wait for a slot
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(3)
    raise RuntimeError(f"gave up on {path}")


def main():
    raw, months = sys.argv[1], sys.argv[2:]
    jobs = [(j, URL.format(m)) for m in months for j in plan(raw, m)]
    with ThreadPoolExecutor(WORKERS) as ex:
        for path, n in ex.map(lambda a: fetch(*a), jobs):
            print(f"done {os.path.basename(path)} {n:,}", flush=True)
    for m in months:
        out = os.path.join(raw, f"games_{m}.pgn.zst")
        with open(out, "wb") as fo:
            for path, s, e in plan(raw, m):
                assert os.path.getsize(path) == e - s + 1, path
                with open(path, "rb") as fi:
                    while chunk := fi.read(1 << 24):
                        fo.write(chunk)
        print(f"{m}: {os.path.getsize(out):,} bytes", flush=True)


if __name__ == "__main__":
    main()
